"""Notifier agent: in-app alerts plus WhatsApp click-to-chat links (free, no API key)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from app.models import Notification
from app.services.repository import Repository


def whatsapp_link(phone: str, message: str) -> str | None:
    """Build a wa.me link. Indian 10-digit numbers get the +91 country code."""
    digits = phone.lstrip("+")
    if not digits:
        return None
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(message)}"


def notify(repo: Repository, item_id: str, message: str, link: str | None = None) -> Notification:
    note = Notification(
        id=uuid.uuid4().hex,
        item_id=item_id,
        message=message,
        link=link,
        created_at=datetime.now(timezone.utc),
    )
    repo.add_notification(note)
    return note
