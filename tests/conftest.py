from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.services.ai import FallbackAI


@pytest.fixture
def settings(tmp_path):
    return replace(
        get_settings(),
        gemini_api_key=None,
        sqlite_path=str(tmp_path / "test.db"),
        seed_demo=False,
        rate_limit_per_minute=1000,
    )


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings, ai=FallbackAI()))


def iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


def report(client: TestClient, **overrides):
    data = {
        "kind": "found",
        "description": "Blue Milton steel water bottle with a dent near the cap",
        "secret_details": "NIAT sticker on the bottom",
        "location_name": "Library",
        "occurred_at": iso(2),
        "contact_name": "Finder",
        "contact_phone": "9876543210",
        "lat": "17.4401",
        "lng": "78.3489",
    }
    data.update(overrides)
    files = data.pop("files", None)
    return client.post("/api/items", data=data, files=files)
