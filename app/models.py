"""Data models. Pydantic validates every value that comes from a user."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, field_validator

CATEGORIES = [
    "phone", "wallet", "keys", "bag", "id_card", "earphones", "laptop",
    "bottle", "umbrella", "jewellery", "clothing", "book", "watch", "other",
]

_PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")


class ItemKind(str, Enum):
    LOST = "lost"
    FOUND = "found"


class ItemStatus(str, Enum):
    OPEN = "open"
    RETURNED = "returned"


class ItemProfile(BaseModel):
    """Structured description the Describer agent extracts from photo + text."""

    category: str = "other"
    title: str = Field(default="Item", max_length=80)
    colors: list[str] = Field(default_factory=list)
    brand: str | None = None
    features: list[str] = Field(default_factory=list)
    alt_text: str = Field(default="Photo of a reported item", max_length=200)

    @field_validator("category")
    @classmethod
    def _known_category(cls, value: str) -> str:
        value = value.strip().lower().replace(" ", "_")
        return value if value in CATEGORIES else "other"

    @field_validator("colors", "features")
    @classmethod
    def _clean_list(cls, values: list[str]) -> list[str]:
        return [v.strip().lower()[:40] for v in values if v and v.strip()][:8]

    def search_text(self) -> str:
        parts = [self.category, self.title, self.brand or "", *self.colors, *self.features]
        return " ".join(p for p in parts if p)


class ItemCreate(BaseModel):
    """Fields of the report form (the photo is uploaded separately)."""

    kind: ItemKind
    description: str = Field(min_length=10, max_length=1000)
    secret_details: str = Field(default="", max_length=500)
    location_name: str = Field(min_length=2, max_length=120)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    occurred_at: datetime
    contact_name: str = Field(min_length=1, max_length=60)
    contact_phone: str = Field(default="", max_length=16)

    @field_validator("description", "secret_details", "location_name", "contact_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        value = re.sub(r"[\s\-()]", "", value)
        if value and not _PHONE_RE.match(value):
            raise ValueError("Phone must be 10-15 digits, optionally starting with +")
        return value

    @field_validator("occurred_at")
    @classmethod
    def _not_future(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        if (value - datetime.now(timezone.utc)).total_seconds() > 3600:
            raise ValueError("Date cannot be in the future")
        return value


class Item(ItemCreate):
    """A stored report. Secret fields never leave the server (see PublicItem)."""

    id: str
    profile: ItemProfile
    embedding: list[float] = Field(default_factory=list)
    has_image: bool = False
    status: ItemStatus = ItemStatus.OPEN
    token_hash: str
    created_at: datetime
    returned_at: datetime | None = None


class PublicItem(BaseModel):
    """What anyone may see: no secret details, no phone, no token."""

    id: str
    kind: ItemKind
    description: str
    location_name: str
    occurred_at: datetime
    profile: ItemProfile
    has_image: bool
    status: ItemStatus
    image_url: str | None

    @classmethod
    def from_item(cls, item: Item) -> "PublicItem":
        return cls(
            id=item.id,
            kind=item.kind,
            description=item.description,
            location_name=item.location_name,
            occurred_at=item.occurred_at,
            profile=item.profile,
            has_image=item.has_image,
            status=item.status,
            image_url=f"/api/items/{item.id}/image" if item.has_image else None,
        )


class Match(BaseModel):
    item: PublicItem
    score: int = Field(ge=0, le=100)
    reasons: list[str]


class ClaimStatus(str, Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Claim(BaseModel):
    id: str
    lost_item_id: str
    found_item_id: str
    questions: list[str]
    expected_answers: list[str]  # server-side only
    status: ClaimStatus = ClaimStatus.PENDING
    created_at: datetime


class ClaimAnswers(BaseModel):
    token: str = Field(min_length=10, max_length=100)
    answers: list[str] = Field(min_length=1, max_length=5)

    @field_validator("answers")
    @classmethod
    def _answers(cls, values: list[str]) -> list[str]:
        cleaned = [" ".join(v.split())[:300] for v in values]
        if any(not v for v in cleaned):
            raise ValueError("Please answer every question")
        return cleaned


class ClaimStart(BaseModel):
    lost_item_id: str = Field(min_length=6, max_length=40)
    found_item_id: str = Field(min_length=6, max_length=40)
    token: str = Field(min_length=10, max_length=100)


class Notification(BaseModel):
    id: str
    item_id: str
    message: str
    link: str | None = None
    created_at: datetime


class Verdict(BaseModel):
    """Result of the Verifier agent judging the claimant's answers."""

    correct: list[bool]
    confidence: float = Field(ge=0, le=1)
    reason: str = ""

    @property
    def passed(self) -> bool:
        needed = max(1, (len(self.correct) * 2 + 2) // 3)  # at least two thirds
        return sum(self.correct) >= needed and self.confidence >= 0.6


class HistoryEvent(BaseModel):
    """One public line of the campus lost & found log (no names, phones or secrets)."""

    type: str  # "lost" | "found" | "returned"
    item_id: str
    title: str
    category: str
    location_name: str
    at: datetime


class HistoryStats(BaseModel):
    lost: int
    found: int
    returned: int


class History(BaseModel):
    stats: HistoryStats
    events: list[HistoryEvent]
