"""Matcher agent: scores how likely a lost report and a found report are the same item.

    score = 0.60 x similarity  (Gemini embeddings or word overlap, plus colours)
          + 0.25 x closeness in distance
          + 0.15 x closeness in time

Every score comes with plain-language reasons the user can check.
"""

from __future__ import annotations

import math

from app.models import Item
from app.services.ai import cosine, lexical_similarity

W_SIMILARITY, W_DISTANCE, W_TIME = 0.60, 0.25, 0.15
EARTH_RADIUS_KM = 6371.0


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def distance_score(lost: Item, found: Item) -> tuple[float, str | None]:
    if None not in (lost.lat, lost.lng, found.lat, found.lng):
        km = haversine_km(lost.lat, lost.lng, found.lat, found.lng)  # type: ignore[arg-type]
        label = f"{round(km * 1000)} m apart" if km < 1 else f"{km:.1f} km apart"
        return (1.0 if km <= 0.3 else clamp(1 - (km - 0.3) / 5)), label
    if lexical_similarity(lost.location_name, found.location_name) >= 0.5:
        return 0.9, f"Same place: {found.location_name}"
    return 0.4, None  # unknown distance: neutral, not a penalty


def time_score(lost: Item, found: Item) -> tuple[float, str | None]:
    hours = (found.occurred_at - lost.occurred_at).total_seconds() / 3600
    if hours < -24:  # found well before it was lost: impossible
        return 0.0, None
    if hours <= 48:
        if hours < 1:
            label = "Found within an hour of being lost"
        else:
            n = round(hours)
            label = f"Found {n} hour{'' if n == 1 else 's'} after it was lost"
        return 1.0, label
    days = hours / 24
    return clamp(1 - (hours - 48) / (14 * 24 - 48)), f"Found {days:.0f} days after it was lost"


def similarity(lost: Item, found: Item) -> float:
    if lost.embedding and found.embedding and len(lost.embedding) == len(found.embedding):
        text = clamp((cosine(lost.embedding, found.embedding) - 0.55) / 0.35)
    else:
        a = f"{lost.profile.search_text()} {lost.description}"
        b = f"{found.profile.search_text()} {found.description}"
        text = clamp(lexical_similarity(a, b) / 0.5)
    lc, fc = set(lost.profile.colors), set(found.profile.colors)
    colors = len(lc & fc) / len(lc | fc) if lc and fc else 0.5
    return 0.8 * text + 0.2 * colors


def score_pair(lost: Item, found: Item) -> tuple[float, list[str]]:
    """Return (score 0..1, reasons). Score is 0 when the times make a match impossible."""
    t_score, t_reason = time_score(lost, found)
    if t_score == 0:
        return 0.0, []
    sim = similarity(lost, found)
    d_score, d_reason = distance_score(lost, found)
    total = W_SIMILARITY * sim + W_DISTANCE * d_score + W_TIME * t_score

    reasons: list[str] = []
    if lost.profile.category == found.profile.category and lost.profile.category != "other":
        reasons.append(f"Both are a {lost.profile.category.replace('_', ' ')}")
    shared = sorted(set(lost.profile.colors) & set(found.profile.colors))
    if shared:
        reasons.append(f"Same colour: {', '.join(shared)}")
    if lost.profile.brand and lost.profile.brand == found.profile.brand:
        reasons.append(f"Same brand: {lost.profile.brand.title()}")
    if sim >= 0.6:
        reasons.append(f"Descriptions are {round(sim * 100)}% similar")
    reasons += [r for r in (d_reason, t_reason) if r]
    return round(total, 3), reasons
