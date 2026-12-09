from app.agents.notifier import whatsapp_link
from app.main import sniff_image
from app.services.ai import QA, FallbackAI

from .conftest import iso, report

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_health(client):
    body = client.get("/api/health").json()
    assert body == {"status": "ok", "ai": "fallback"}


def test_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_report_hides_private_fields(client):
    response = report(client)
    assert response.status_code == 201
    item = response.json()["item"]
    assert item["profile"]["category"] == "bottle"
    for secret in ("secret_details", "contact_phone", "token_hash", "embedding"):
        assert secret not in item
    public = client.get(f"/api/items/{item['id']}").json()
    assert "secret_details" not in public


def test_validation_rejects_bad_input(client):
    assert report(client, description="short").status_code == 422
    assert report(client, contact_phone="call me").status_code == 422
    assert report(client, lat="123").status_code == 422
    assert report(client, occurred_at=iso(-48)).status_code == 422  # two days in the future


def test_rejects_non_image_upload(client):
    fake = {"photo": ("evil.png", b"<script>alert(1)</script>", "image/png")}
    assert report(client, files=fake).status_code == 415


def test_accepts_png_upload_and_serves_it(client):
    response = report(client, files={"photo": ("p.png", PNG, "image/png")})
    assert response.status_code == 201
    item_id = response.json()["item"]["id"]
    image = client.get(f"/api/items/{item_id}/image")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"


def test_matches_require_the_owner_token(client):
    item = report(client).json()["item"]
    response = client.get(f"/api/items/{item['id']}/matches", headers={"X-Item-Token": "wrong-token-123"})
    assert response.status_code == 404


def test_full_flow_match_verify_and_notify(client):
    report(client)  # a found bottle
    lost = report(
        client,
        kind="lost",
        description="I lost my blue Milton water bottle, steel, dent near the cap",
        secret_details="",
        occurred_at=iso(4),
        contact_name="Owner",
        contact_phone="9123456780",
    ).json()
    assert lost["matches"], "the lost bottle should match the found bottle"
    found_id = lost["matches"][0]["item"]["id"]

    claim = client.post("/api/claims", json={
        "lost_item_id": lost["item"]["id"], "found_item_id": found_id, "token": lost["token"],
    }).json()
    assert len(claim["questions"]) == 3

    result = client.post(f"/api/claims/{claim['claim_id']}/answers", json={
        "token": lost["token"],
        "answers": ["There is a NIAT sticker on the bottom", "blue milton", "the library"],
    }).json()
    assert result["verified"] is True
    assert result["whatsapp_link"].startswith("https://wa.me/919876543210")

    # The item is no longer open, so it can't be claimed again.
    again = client.post("/api/claims", json={
        "lost_item_id": lost["item"]["id"], "found_item_id": found_id, "token": lost["token"],
    })
    assert again.status_code == 409

    # The hand-back shows up in the public history, with no private fields.
    history = client.get("/api/history").json()
    assert history["stats"] == {"lost": 1, "found": 1, "returned": 1}
    types = [e["type"] for e in history["events"]]
    assert types[0] == "returned" and sorted(types) == ["found", "lost", "returned"]
    flat = str(history)
    for secret in ("NIAT sticker", "9123456780", "9876543210", "Owner"):
        assert secret not in flat


def test_wrong_answers_are_rejected_once(client):
    report(client)
    lost = report(client, kind="lost", description="blue milton bottle with dent",
                  secret_details="", occurred_at=iso(4)).json()
    found_id = lost["matches"][0]["item"]["id"]
    body = {"lost_item_id": lost["item"]["id"], "found_item_id": found_id, "token": lost["token"]}
    claim = client.post("/api/claims", json=body).json()
    result = client.post(f"/api/claims/{claim['claim_id']}/answers",
                         json={"token": lost["token"], "answers": ["no idea", "red", "mars"]}).json()
    assert result["verified"] is False
    assert client.post("/api/claims", json=body).status_code == 409  # no brute force retries


def test_sniff_image_checks_bytes_not_names():
    assert sniff_image(PNG) == "image/png"
    assert sniff_image(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff_image(b"RIFF1234WEBPVP8 ") == "image/webp"
    assert sniff_image(b"GIF89a") is None


def test_whatsapp_link_adds_india_code():
    assert whatsapp_link("9876543210", "hi there") == "https://wa.me/919876543210?text=hi%20there"
    assert whatsapp_link("", "hi") is None


def test_fallback_describer_extracts_profile():
    profile = FallbackAI().describe("Black Samsung phone with a cracked screen", None)
    assert profile.category == "phone"
    assert profile.colors == ["black"]
    assert profile.brand == "samsung"


def test_fallback_judge_needs_two_thirds():
    qas = [QA(question="q", expected_answer=a) for a in ("red sticker", "blue", "library")]
    assert FallbackAI().judge(qas, ["red sticker", "blue", "canteen"]).passed
    assert not FallbackAI().judge(qas, ["green", "blue", "canteen"]).passed


def test_history_starts_empty(client):
    assert client.get("/api/history").json() == {
        "stats": {"lost": 0, "found": 0, "returned": 0}, "events": [],
    }


def test_seed_adds_past_returns_once(settings):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services.ai import FallbackAI

    seeded = TestClient(create_app(replace(settings, seed_demo=True), ai=FallbackAI()))
    stats = seeded.get("/api/history").json()["stats"]
    assert stats["returned"] >= 3 and stats["found"] > stats["returned"]
