from app.services import dns_verify
from tests.conftest import make_project, service_payload


def _service(user):
    c = user["client"]
    p = make_project(c, user["org_id"])
    return c, c.post("/api/services", json=service_payload(p["id"], deploy_now=False)).json()


def test_generated_domain_created(user):
    c, svc = _service(user)
    domains = c.get(f"/api/services/{svc['id']}/domains").json()
    assert domains[0]["hostname"] == "api-server.onrover.test"
    assert domains[0]["kind"] == "generated" and domains[0]["verified"] is True
    assert c.delete(f"/api/domains/{domains[0]['id']}").status_code == 409


def test_custom_domain_verification(user, monkeypatch, jobs):
    c, svc = _service(user)
    r = c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "App.Example.com."})
    assert r.status_code == 201
    d = r.json()
    assert d["hostname"] == "app.example.com" and d["verified"] is False
    txt = d["dns_instructions"]["txt_record"]
    assert txt["name"] == "_rover-challenge.app.example.com"

    monkeypatch.setattr(dns_verify, "RESOLVE_TXT", lambda name: [])
    monkeypatch.setattr(dns_verify, "RESOLVE_CNAME", lambda name: None)
    assert c.post(f"/api/domains/{d['id']}/verify").json()["verified"] is False

    monkeypatch.setattr(dns_verify, "RESOLVE_TXT", lambda name: [txt["value"]] if name == txt["name"] else [])
    v = c.post(f"/api/domains/{d['id']}/verify").json()
    assert v["verified"] is True and v["certificate_status"] == "not_configured"
    assert ("sync_routes", {"region": "local", "service_id": svc["id"]}) in jobs


def test_domain_rules(user):
    c, svc = _service(user)
    assert c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "x.onrover.test"}).status_code == 422
    assert c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "not a domain"}).status_code == 422
    assert c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "a.example.com"}).status_code == 201
    assert c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "a.example.com"}).status_code == 409
    # free plan: 3 custom domains
    c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "b.example.com"})
    c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "c.example.com"})
    r = c.post(f"/api/services/{svc['id']}/domains", json={"hostname": "d.example.com"})
    assert r.status_code == 402
