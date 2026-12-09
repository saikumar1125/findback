from datetime import datetime, timedelta, timezone

from app.agents.matcher import haversine_km, score_pair, time_score
from app.models import Item, ItemKind, ItemProfile

NOW = datetime.now(timezone.utc)


def make(kind, desc, hours_ago, lat=None, lng=None, place="Library", **profile):
    return Item(
        id=f"{kind}-{hours_ago}",
        kind=kind,
        description=desc,
        location_name=place,
        lat=lat,
        lng=lng,
        occurred_at=NOW - timedelta(hours=hours_ago),
        contact_name="x",
        profile=ItemProfile(**profile),
        token_hash="h",
        created_at=NOW,
    )


def test_haversine_known_distance():
    # Hyderabad to Bengaluru is about 500 km in a straight line.
    assert 480 < haversine_km(17.385, 78.4867, 12.9716, 77.5946) < 520


def test_same_item_scores_high():
    lost = make(ItemKind.LOST, "blue milton steel bottle dent cap", 4, 17.44, 78.3488,
                category="bottle", colors=["blue"], brand="milton")
    found = make(ItemKind.FOUND, "blue milton steel bottle with a dent", 2, 17.4401, 78.3489,
                 category="bottle", colors=["blue"], brand="milton")
    score, reasons = score_pair(lost, found)
    assert score >= 0.8
    assert "Same brand: Milton" in reasons
    assert any("m apart" in r for r in reasons)


def test_different_item_scores_low():
    lost = make(ItemKind.LOST, "black leather wallet with metro card", 4, 17.44, 78.34,
                category="wallet", colors=["black"])
    found = make(ItemKind.FOUND, "pink umbrella floral print", 2, 17.60, 78.60,
                 category="wallet", colors=["pink"])
    score, _ = score_pair(lost, found)
    assert score < 0.55


def test_found_long_before_lost_is_impossible():
    lost = make(ItemKind.LOST, "red keys on a ring", 1)
    found = make(ItemKind.FOUND, "red keys on a ring", 100)
    assert time_score(lost, found)[0] == 0
    assert score_pair(lost, found) == (0.0, [])


def test_time_score_decays_with_days():
    lost = make(ItemKind.LOST, "bunch of keys", 24 * 10)
    found_soon = make(ItemKind.FOUND, "bunch of keys", 24 * 10 - 3)
    found_late = make(ItemKind.FOUND, "bunch of keys", 24 * 1)
    assert time_score(lost, found_soon)[0] == 1.0
    assert 0 < time_score(lost, found_late)[0] < 1.0
