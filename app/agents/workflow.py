"""The agentic workflow that ties the four agents together.

report -> Describer (Gemini vision) -> Matcher (embeddings + place + time)
       -> Notifier (alerts the other side of every strong match)
claim  -> Verifier (Gemini writes questions, then judges the answers)
       -> Notifier (shares WhatsApp contact only after the owner is verified)
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timezone

from app.agents.matcher import score_pair
from app.agents.notifier import notify, whatsapp_link
from app.models import (
    Claim,
    ClaimStatus,
    History,
    HistoryEvent,
    HistoryStats,
    Item,
    ItemCreate,
    ItemKind,
    ItemStatus,
    Match,
    PublicItem,
)
from app.services.ai import QA, AIProvider
from app.services.repository import Repository

log = logging.getLogger("findback.workflow")


class WorkflowError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_ok(item: Item, token: str) -> bool:
    return hmac.compare_digest(item.token_hash, hash_token(token))


class Workflow:
    def __init__(self, repo: Repository, ai: AIProvider, threshold: float) -> None:
        self.repo = repo
        self.ai = ai
        self.threshold = threshold

    # ---- reporting -----------------------------------------------------------
    def report(self, data: ItemCreate, image: tuple[str, bytes] | None) -> tuple[Item, str, list[Match]]:
        """Describe, store and match a new report. Returns (item, owner token, matches)."""
        profile = self.ai.describe(data.description, image)  # Agent 1: Describer
        embedding = self.ai.embed([f"{profile.search_text()}. {data.description}"])[0]
        token = secrets.token_urlsafe(24)
        item = Item(
            **data.model_dump(),
            id=uuid.uuid4().hex[:12],
            profile=profile,
            embedding=embedding,
            has_image=image is not None,
            token_hash=hash_token(token),
            created_at=datetime.now(timezone.utc),
        )
        self.repo.save_item(item)
        if image:
            self.repo.save_image(item.id, image[0], image[1])

        matches = self.matches_for(item)  # Agent 2: Matcher
        for match in matches:  # Agent 4: Notifier tells the other side
            notify(
                self.repo,
                match.item.id,
                f"New possible match ({match.score}%): a {item.kind.value} "
                f"{profile.title.lower()} reported at {item.location_name}.",
            )
        log.info("Reported %s %s with %d matches", item.kind.value, item.id, len(matches))
        return item, token, matches

    def matches_for(self, item: Item, limit: int = 5) -> list[Match]:
        other = ItemKind.FOUND if item.kind == ItemKind.LOST else ItemKind.LOST
        scored: list[Match] = []
        for cand in self.repo.candidates(other, item.profile.category):
            lost, found = (item, cand) if item.kind == ItemKind.LOST else (cand, item)
            score, reasons = score_pair(lost, found)
            if score >= self.threshold:
                scored.append(
                    Match(item=PublicItem.from_item(cand), score=round(score * 100), reasons=reasons)
                )
        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:limit]

    def owned_item(self, item_id: str, token: str) -> Item:
        item = self.repo.get_item(item_id)
        if not item or not token_ok(item, token):
            raise WorkflowError(404, "Report not found or the access key is wrong.")
        return item

    # ---- claiming -------------------------------------------------------------
    def start_claim(self, lost_id: str, found_id: str, token: str) -> Claim:
        lost = self.owned_item(lost_id, token)
        found = self.repo.get_item(found_id)
        if lost.kind != ItemKind.LOST or not found or found.kind != ItemKind.FOUND:
            raise WorkflowError(400, "A claim links your lost report to a found item.")
        if found.status != ItemStatus.OPEN:
            raise WorkflowError(409, "This item has already been returned to its owner.")

        existing = self.repo.find_claim(lost_id, found_id)
        if existing:
            if existing.status == ClaimStatus.REJECTED:
                raise WorkflowError(409, "Verification already failed for this item.")
            return existing

        qas = self.ai.make_questions(found)  # Agent 3: Verifier writes the questions
        claim = Claim(
            id=uuid.uuid4().hex[:12],
            lost_item_id=lost_id,
            found_item_id=found_id,
            questions=[qa.question for qa in qas],
            expected_answers=[qa.expected_answer for qa in qas],
            created_at=datetime.now(timezone.utc),
        )
        self.repo.save_claim(claim)
        return claim

    def answer_claim(self, claim_id: str, answers: list[str], token: str) -> dict:
        claim = self.repo.get_claim(claim_id)
        if not claim:
            raise WorkflowError(404, "Claim not found.")
        lost = self.owned_item(claim.lost_item_id, token)
        found = self.repo.get_item(claim.found_item_id)
        if not found:
            raise WorkflowError(404, "The found item no longer exists.")
        if claim.status != ClaimStatus.PENDING:
            raise WorkflowError(409, "This claim has already been decided.")
        if len(answers) != len(claim.questions):
            raise WorkflowError(400, "Please answer every question.")

        qas =[QA(question=q, expected_answer=a) for q, a in zip(claim.questions, claim.expected_answers)]
        verdict = self.ai.judge(qas, answers)  # Agent 3: Verifier judges
        claim.status = ClaimStatus.VERIFIED if verdict.passed else ClaimStatus.REJECTED
        self.repo.save_claim(claim)

        if not verdict.passed:
            notify(self.repo, found.id, "Someone tried to claim this item but failed verification.")
            return {"verified": False, "message": "The answers did not match. The finder has been told."}

        returned_at = datetime.now(timezone.utc)
        for item in (lost, found):
            item.status = ItemStatus.RETURNED
            item.returned_at = returned_at
            self.repo.save_item(item)
        title = found.profile.title.lower()
        to_finder = whatsapp_link(
            found.contact_phone,
            f"Hi {found.contact_name}, I'm {lost.contact_name}. FindBack verified that the "
            f"{title} you found at {found.location_name} is mine. When can I collect it?",
        )
        to_owner = whatsapp_link(
            lost.contact_phone,
            f"Hi {lost.contact_name}, I'm {found.contact_name}. I found your {title}. "
            "Let's arrange the hand-back.",
        )
        notify(
            self.repo,
            found.id,
            f"Owner verified: {lost.contact_name} proved the {title} is theirs. Please arrange the hand-back.",
            to_owner,
        )
        notify(self.repo, lost.id, f"Verified! {found.contact_name} has your {title}.", to_finder)
        return {
            "verified": True,
            "message": f"Verified! {found.contact_name} has your {title}.",
            "finder_name": found.contact_name,
            "whatsapp_link": to_finder,
        }


def build_history(repo: Repository, limit: int = 40) -> History:
    """Public lost & found log: every report and every hand-back, newest first."""
    events: list[HistoryEvent] = []
    for item in repo.all_items():
        base = {
            "item_id": item.id,
            "title": item.profile.title,
            "category": item.profile.category,
            "location_name": item.location_name,
        }
        events.append(HistoryEvent(type=item.kind.value, at=item.created_at, **base))
        if item.kind == ItemKind.FOUND and item.returned_at:
            events.append(HistoryEvent(type="returned", at=item.returned_at, **base))
    events.sort(key=lambda e: e.at, reverse=True)
    return History(stats=HistoryStats(**repo.stats()), events=events[:limit])
