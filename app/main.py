"""FindBack: AI-powered Lost & Found. FastAPI entry point."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.agents.workflow import Workflow, WorkflowError, build_history
from app.config import Settings, get_settings
from app.models import ClaimAnswers, ClaimStart, History, ItemCreate, ItemKind, PublicItem
from app.seed import seed_demo
from app.services.ai import AIProvider, FallbackAI, GeminiAI
from app.services.repository import Repository

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("findback")

STATIC_DIR = Path(__file__).parent / "static"
IMAGE_SIGNATURES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}


def build_ai(settings: Settings) -> AIProvider:
    if settings.ai_enabled:
        return GeminiAI(
            settings.gemini_api_key or "", settings.gemini_model, settings.embed_model, settings.embed_dims
        )
    log.warning("GEMINI_API_KEY not set: running in offline fallback mode")
    return FallbackAI()


def sniff_image(body: bytes) -> str | None:
    """Trust the file's bytes, not its name or the browser's content type."""
    for signature, mime in IMAGE_SIGNATURES.items():
        if body.startswith(signature):
            return mime
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return None


def create_app(settings: Settings | None = None, ai: AIProvider | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(title="FindBack", version="1.0.0")
    hits: dict[str, deque[float]] = defaultdict(deque)
    init_lock = threading.Lock()

    def wf(request: Request) -> Workflow:
        """Create the workflow on first use (serverless hosts may skip startup events)."""
        state = request.app.state
        if not hasattr(state, "workflow"):
            with init_lock:
                if not hasattr(state, "workflow"):
                    repo = Repository(settings.sqlite_path)
                    provider = ai or build_ai(settings)
                    if settings.seed_demo and (added := seed_demo(repo, provider)):
                        log.info("Seeded %d demo items", added)
                    state.ai_name = provider.name
                    state.workflow = Workflow(repo, provider, settings.match_threshold)
        return state.workflow

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Simple per-IP rate limit on writes (protects the Gemini quota).
        if request.method == "POST":
            forwarded = request.headers.get("x-forwarded-for", "")
            ip = forwarded.split(",")[0].strip() or (request.client.host if request.client else "?")
            now = time.monotonic()
            window = hits[ip]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= settings.rate_limit_per_minute:
                return JSONResponse({"detail": "Too many requests. Please wait a minute."}, 429)
            window.append(now)
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; script-src 'self'; "
            "style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(self), camera=(self)"
        return response

    @app.exception_handler(WorkflowError)
    async def workflow_error(_: Request, exc: WorkflowError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)

    # ---- API ------------------------------------------------------------------
    @app.get("/api/health")
    def health(request: Request) -> dict:
        wf(request)
        return {"status": "ok", "ai": request.app.state.ai_name}

    @app.get("/api/items/recent", response_model=list[PublicItem])
    def recent(request: Request, kind: ItemKind = ItemKind.FOUND) -> list[PublicItem]:
        return [PublicItem.from_item(i) for i in wf(request).repo.recent(kind)]

    @app.get("/api/history", response_model=History)
    def history(request: Request) -> History:
        return build_history(wf(request).repo)

    @app.post("/api/items", status_code=201)
    async def report_item(
        request: Request,
        kind: Annotated[ItemKind, Form()],
        description: Annotated[str, Form()],
        location_name: Annotated[str, Form()],
        occurred_at: Annotated[datetime, Form()],
        contact_name: Annotated[str, Form()],
        secret_details: Annotated[str, Form()] = "",
        contact_phone: Annotated[str, Form()] = "",
        lat: Annotated[float | None, Form()] = None,
        lng: Annotated[float | None, Form()] = None,
        photo: Annotated[UploadFile | None, File()] = None,
    ) -> dict:
        try:
            data = ItemCreate(
                kind=kind, description=description, secret_details=secret_details,
                location_name=location_name, lat=lat, lng=lng, occurred_at=occurred_at,
                contact_name=contact_name, contact_phone=contact_phone,
            )
        except ValidationError as exc:
            raise HTTPException(422, [e["msg"] for e in exc.errors()]) from exc

        image = None
        if photo is not None and photo.filename:
            body = await photo.read(settings.max_upload_bytes + 1)
            if len(body) > settings.max_upload_bytes:
                raise HTTPException(413, "Photo is too large (max 5 MB).")
            mime = sniff_image(body)
            if not mime:
                raise HTTPException(415, "Photo must be a JPG, PNG or WEBP image.")
            image = (mime, body)

        item, token, matches = wf(request).report(data, image)
        return {"item": PublicItem.from_item(item), "token": token, "matches": matches}

    @app.get("/api/items/{item_id}", response_model=PublicItem)
    def get_item(request: Request, item_id: str) -> PublicItem:
        item = wf(request).repo.get_item(item_id)
        if not item:
            raise HTTPException(404, "Item not found.")
        return PublicItem.from_item(item)

    @app.get("/api/items/{item_id}/image")
    def get_image(request: Request, item_id: str) -> Response:
        stored = wf(request).repo.get_image(item_id)
        if not stored:
            raise HTTPException(404, "No photo for this item.")
        return Response(stored[1], media_type=stored[0], headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/api/items/{item_id}/matches")
    def get_matches(request: Request, item_id: str, x_item_token: Annotated[str, Header()]) -> dict:
        item = wf(request).owned_item(item_id, x_item_token)
        return {"item": PublicItem.from_item(item), "matches": wf(request).matches_for(item)}

    @app.get("/api/items/{item_id}/notifications")
    def get_notifications(request: Request, item_id: str, x_item_token: Annotated[str, Header()]) -> list:
        wf(request).owned_item(item_id, x_item_token)
        return wf(request).repo.notifications_for(item_id)

    @app.post("/api/claims", status_code=201)
    def start_claim(request: Request, body: ClaimStart) -> dict:
        claim = wf(request).start_claim(body.lost_item_id, body.found_item_id, body.token)
        return {"claim_id": claim.id, "questions": claim.questions, "status": claim.status}

    @app.post("/api/claims/{claim_id}/answers")
    def answer_claim(request: Request, claim_id: str, body: ClaimAnswers) -> dict:
        return wf(request).answer_claim(claim_id, body.answers, body.token)

    # ---- Web UI ---------------------------------------------------------------
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
