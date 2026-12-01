from app.core.db import SessionLocal
from app.models import ContactMessage

GOOD = {"name": "Ada", "email": "Ada@Example.com", "topic": "sales", "message": "We would like to try Rover."}


def test_contact_stores_message(client):
    r = client.post("/api/contact", json=GOOD)
    assert r.status_code == 202 and r.json()["status"] == "received"
    with SessionLocal() as db:
        m = db.query(ContactMessage).one()
        assert m.email == "ada@example.com" and m.topic == "sales"


def test_contact_validation(client):
    assert client.post("/api/contact", json={**GOOD, "email": "nope"}).status_code == 422
    assert client.post("/api/contact", json={**GOOD, "message": "short"}).status_code == 422
    assert client.post("/api/contact", json={**GOOD, "topic": "spam"}).status_code == 422
    assert client.post("/api/contact", json={**GOOD, "name": "   "}).status_code == 422


def test_contact_honeypot_and_rate_limit(client):
    assert client.post("/api/contact", json={**GOOD, "website": "x"}).status_code == 202
    with SessionLocal() as db:
        assert db.query(ContactMessage).count() == 0
    codes = [client.post("/api/contact", json=GOOD).status_code for _ in range(6)]
    assert codes.count(202) == 4 and codes[-1] == 429  # 5 per hour, the honeypot hit counted too


def test_contact_reports_email_truthfully(client, monkeypatch):
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "contact_inbox", "inbox@example.com")
    assert client.post("/api/contact", json=GOOD).json()["emailed"] is False  # console backend never claims delivery
    from app.api.routes import contact as contact_route
    monkeypatch.setattr(s, "email_backend", "smtp")
    monkeypatch.setattr(contact_route, "send_email", lambda *a, **k: (_ for _ in ()).throw(OSError("smtp down")))
    r = client.post("/api/contact", json={**GOOD, "email": "b@example.com"})
    assert r.status_code == 202 and r.json()["emailed"] is False  # stored, failure reported honestly
    monkeypatch.setattr(contact_route, "send_email", lambda *a, **k: None)
    assert client.post("/api/contact", json={**GOOD, "email": "c@example.com"}).json()["emailed"] is True
