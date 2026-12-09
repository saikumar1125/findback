"""Demo data so the app never looks empty. All items are fictional."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from app.agents.workflow import hash_token
from app.models import Item, ItemKind, ItemProfile, ItemStatus
from app.services.ai import AIProvider
from app.services.repository import Repository

# (description, secret, place, lat, lng, hours ago, profile)
_FOUND = [
    ("Blue Milton steel water bottle with a dent near the cap",
     "NIAT sticker on the bottom and a name 'R.K.' scratched on it",
     "Library, 2nd floor", 17.4401, 78.3489, 3,
     ItemProfile(category="bottle", title="Blue Milton bottle", colors=["blue"], brand="milton",
                 features=["steel", "dent near cap"], alt_text="A blue steel water bottle")),
    ("White wireless earbuds in a charging case, case has a small crack",
     "Left earbud has a red dot drawn with marker; case is engraved with 'S'",
     "Canteen", 17.4405, 78.3495, 5,
     ItemProfile(category="earphones", title="White earbuds case", colors=["white"], brand="boat",
                 features=["charging case", "crack on case"], alt_text="White earbuds in a case")),
    ("Black leather wallet found under a bench",
     "Contains a metro card and a photo of a dog",
     "Main gate bus stop", 17.4390, 78.3480, 20,
     ItemProfile(category="wallet", title="Black leather wallet", colors=["black"],
                 features=["leather", "bifold"], alt_text="A black leather wallet")),
    ("Bunch of three keys on a red Spider-Man keychain",
     "One key is a small silver bike key with a blue rubber cap",
     "Parking lot B", 17.4410, 78.3500, 8,
     ItemProfile(category="keys", title="Keys on red keychain", colors=["red", "silver"],
                 features=["three keys", "keychain"], alt_text="Three keys on a red keychain")),
    ("Grey Wildcraft backpack with a laptop sleeve",
     "Inside there is a blue maths notebook and a broken calculator",
     "Seminar hall", 17.4398, 78.3492, 26,
     ItemProfile(category="bag", title="Grey Wildcraft backpack", colors=["grey"], brand="wildcraft",
                 features=["laptop sleeve", "two straps"], alt_text="A grey backpack")),
    ("Black umbrella with a wooden handle",
     "Handle has a rubber band wrapped around it",
     "Block C entrance", 17.4402, 78.3486, 30,
     ItemProfile(category="umbrella", title="Black umbrella", colors=["black"],
                 features=["wooden handle", "long"], alt_text="A folded black umbrella")),
    ("Student ID card on a green lanyard",
     "The lanyard has a broken clip and a Pokémon pin",
     "Computer lab 3", 17.4399, 78.3490, 2,
     ItemProfile(category="id_card", title="ID card on green lanyard", colors=["green"],
                 features=["lanyard", "photo id"], alt_text="An ID card on a green lanyard")),
    ("Silver analog watch with a metal strap",
     "Back of the watch is engraved 'Happy 18th'",
     "Basketball court", 17.4412, 78.3478, 48,
     ItemProfile(category="watch", title="Silver Titan watch", colors=["silver"], brand="titan",
                 features=["analog", "metal strap"], alt_text="A silver wrist watch")),
]


# Already handed back: (description, place, found hours ago, returned hours ago, profile)
_RETURNED = [
    ("Black HP laptop charger left on a desk", "Computer lab 1", 52, 49,
     ItemProfile(category="other", title="HP laptop charger", colors=["black"], brand="hp",
                 features=["65w", "round pin"], alt_text="A black laptop charger")),
    ("Brown spectacles in a hard blue case", "Library, 1st floor", 75, 70,
     ItemProfile(category="other", title="Spectacles in blue case", colors=["brown", "blue"],
                 features=["hard case"], alt_text="Brown spectacles in a blue case")),
    ("Red hoodie with a college fest print", "Auditorium", 98, 90,
     ItemProfile(category="clothing", title="Red fest hoodie", colors=["red"],
                 features=["hoodie", "printed"], alt_text="A red hoodie")),
    ("Calculator, Casio fx-991ES, with initials on the back", "Exam hall 2", 120, 117,
     ItemProfile(category="other", title="Casio calculator", colors=["grey"], brand="casio",
                 features=["scientific"], alt_text="A grey scientific calculator")),
]


def seed_demo(repo: Repository, ai: AIProvider) -> int:
    """Insert the demo found-items when none are open. Returns how many were added."""
    if repo.count_open(ItemKind.FOUND) > 0:
        return 0
    first_run = repo.stats()["found"] == 0
    now = datetime.now(timezone.utc)
    texts = [f"{p.search_text()}. {d}" for d, *_rest, p in _FOUND]
    embeddings = ai.embed(texts)  # one batched call
    for (desc, secret, place, lat, lng, hours, profile), emb in zip(_FOUND, embeddings):
        repo.save_item(
            Item(
                id=uuid.uuid4().hex[:12],
                kind=ItemKind.FOUND,
                description=desc,
                secret_details=secret,
                location_name=place,
                lat=lat,
                lng=lng,
                occurred_at=now - timedelta(hours=hours),
                contact_name="Campus Help Desk",
                contact_phone="",
                profile=profile,
                embedding=emb,
                token_hash=hash_token(secrets.token_urlsafe(24)),
                created_at=now - timedelta(hours=hours),
            )
        )
    for desc, place, found_h, returned_h, profile in _RETURNED if first_run else []:
        # Each past return has the owner's lost report and the finder's found report.
        for kind, reported_h, who in ((ItemKind.LOST, found_h + 2, "Student"),
                                      (ItemKind.FOUND, found_h, "Campus Help Desk")):
            repo.save_item(
                Item(
                    id=uuid.uuid4().hex[:12],
                    kind=kind,
                    description=desc,
                    location_name=place,
                    occurred_at=now - timedelta(hours=found_h + 3),
                    contact_name=who,
                    profile=profile,
                    status=ItemStatus.RETURNED,
                    token_hash=hash_token(secrets.token_urlsafe(24)),
                    created_at=now - timedelta(hours=reported_h),
                    returned_at=now - timedelta(hours=returned_h),
                )
            )
    return len(_FOUND)
