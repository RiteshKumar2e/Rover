"""Custom-domain edge (Cloudflare Tunnel in front of Traefik). See docs/CUSTOM_DOMAIN.md."""
import asyncio
import json
import re
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.requests import Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.config import get_settings
from app.security import ratelimit
from app.services import deploys
from app.workers import pipeline


def _route(tmp_path, monkeypatch, **settings):
    s = get_settings()
    for k, v in {"traefik_routes_dir": str(tmp_path), **settings}.items():
        monkeypatch.setattr(s, k, v)
    pipeline.write_route("shop", ["shop.riteshkr.xyz"], "http://rover-svc-shop:8080")
    return (tmp_path / "shop.yml").read_text()


def test_tls_terminated_at_cloudflare_keeps_routes_on_plain_http(tmp_path, monkeypatch):
    out = _route(tmp_path, monkeypatch, deployment_url_scheme="https", edge_tls_terminated=True)
    assert "entryPoints: [web]" in out and "redirectScheme" not in out and "tls:" not in out


def test_traefik_terminates_tls_without_the_edge_flag(tmp_path, monkeypatch):
    out = _route(tmp_path, monkeypatch, deployment_url_scheme="https", edge_tls_terminated=False)
    assert "entryPoints: [websecure]" in out and "redirectScheme" in out


def test_generated_hostname_follows_the_current_base_domain(monkeypatch):
    monkeypatch.setattr(get_settings(), "deployment_base_domain", "riteshkr.xyz")
    old = SimpleNamespace(hostname="assesment.localhost")  # stored when the base was localhost
    db = SimpleNamespace(scalars=lambda _q: SimpleNamespace(all=lambda: [old]))
    hosts = pipeline._hostnames(db, SimpleNamespace(id="s1", slug="assesment"))
    assert hosts[0] == "assesment.riteshkr.xyz" and "assesment.localhost" in hosts


def test_platform_subdomains_cannot_become_service_slugs():
    db = SimpleNamespace(scalar=lambda _q: None)  # no existing services
    for name in ("api", "App", "rover", "www"):
        assert deploys.unique_service_slug(db, name) not in deploys.RESERVED_SLUGS
    assert deploys.unique_service_slug(db, "api") == "api-2"
    assert deploys.unique_service_slug(db, "portfolio") == "portfolio"


def _req(headers):
    return Request({"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                    "client": ("172.18.0.5", 1234)})


def test_cf_connecting_ip_only_when_trusted(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "trust_cloudflare_headers", False)
    assert ratelimit.client_ip(_req({"cf-connecting-ip": "203.0.113.9"})) == "172.18.0.5"
    monkeypatch.setattr(s, "trust_cloudflare_headers", True)
    assert ratelimit.client_ip(_req({"cf-connecting-ip": "203.0.113.9"})) == "203.0.113.9"
    assert ratelimit.client_ip(_req({})) == "172.18.0.5"


def _forwarded_allow_ips():
    """The value uvicorn receives from the API image's CMD, after JSON and shell unquoting."""
    dockerfile = Path(__file__).resolve().parents[2] / "infrastructure" / "docker" / "api.Dockerfile"
    cmd = json.loads(re.search(r"^CMD (\[.*\])\s*$", dockerfile.read_text(encoding="utf-8"), re.M).group(1))
    assert cmd[:2] == ["sh", "-c"]
    flag = "--forwarded-allow-ips="
    [value] = [a.removeprefix(flag) for a in shlex.split(cmd[2]) if a.startswith(flag)]
    return value


def _client_seen_by_app(peer, forwarded_for):
    seen = []

    async def app(scope, receive, send):
        seen.append(scope["client"][0])

    scope = {"type": "http", "scheme": "http", "client": (peer, 1234),
             "headers": [(b"x-forwarded-for", forwarded_for.encode())]}
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=_forwarded_allow_ips())(scope, None, None))
    return seen[0]


def test_forged_x_forwarded_for_entry_is_not_the_client():
    assert "*" not in _forwarded_allow_ips()
    # The visitor sent "6.6.6.6"; the proxies appended the real address and their own.
    assert _client_seen_by_app("172.19.0.5", "6.6.6.6, 203.0.113.9, 172.18.0.5") == "203.0.113.9"


def test_x_forwarded_for_from_an_untrusted_peer_is_ignored():
    assert _client_seen_by_app("198.51.100.7", "6.6.6.6") == "198.51.100.7"


@pytest.mark.parametrize(("trusted", "stored"), [(True, "203.0.113.9"), (False, "testclient")])
def test_session_stores_the_cloudflare_visitor_only_when_trusted(client, monkeypatch, trusted, stored):
    from app.core.db import SessionLocal
    from app.models import UserSession
    from tests.conftest import register
    monkeypatch.setattr(get_settings(), "trust_cloudflare_headers", trusted)
    client.headers["CF-Connecting-IP"] = "203.0.113.9"
    register(client)
    with SessionLocal() as db:
        assert {s.ip_address for s in db.query(UserSession)} == {stored}  # "testclient" is TestClient's peer


def test_generated_domain_moves_to_the_new_base_domain(user, jobs, monkeypatch):
    from tests.conftest import make_project, service_payload
    c = user["client"]
    svc = c.post("/api/services", json=service_payload(make_project(c, user["org_id"])["id"])).json()
    before = c.get(f"/api/services/{svc['id']}/domains").json()
    assert before[0]["hostname"].endswith(".onrover.test")  # created under the old base domain
    s = get_settings()
    monkeypatch.setattr(s, "deployment_base_domain", "riteshkr.xyz")
    monkeypatch.setattr(s, "deployment_url_scheme", "https")
    monkeypatch.setattr(s, "edge_tls_terminated", True)
    assert pipeline.sync_generated_domains() == 2  # hostname + HTTPS status
    after = c.get(f"/api/services/{svc['id']}/domains").json()
    assert after[0]["hostname"] == f"{svc['slug']}.riteshkr.xyz" and after[0]["certificate_status"] == "edge"
    assert pipeline.sync_generated_domains() == 0  # idempotent


def test_service_url_ignores_quick_tunnel_when_a_domain_serves_services(user, jobs, monkeypatch):
    from app.core.db import SessionLocal
    from app.models import Domain, Service
    from tests.conftest import make_project, service_payload
    c = user["client"]
    svc = c.post("/api/services", json=service_payload(make_project(c, user["org_id"])["id"])).json()
    with SessionLocal() as db:  # a leftover per-service Quick Tunnel row from an earlier run
        row = db.get(Service, svc["id"])
        db.add(Domain(service_id=row.id, organization_id=row.organization_id, hostname="old-words.trycloudflare.com",
                      kind="tunnel", verification_token="t", certificate_status="issued"))
        db.commit()
    s = get_settings()
    monkeypatch.setattr(s, "service_tunnels", True)
    assert c.get(f"/api/services/{svc['id']}").json()["url"] == "https://old-words.trycloudflare.com"
    monkeypatch.setattr(s, "service_tunnels", False)
    monkeypatch.setattr(s, "deployment_base_domain", "riteshkr.xyz")
    monkeypatch.setattr(s, "deployment_url_scheme", "https")
    assert c.get(f"/api/services/{svc['id']}").json()["url"] == f"https://{svc['slug']}.riteshkr.xyz"
