"""Public edge helpers shared by the API and the worker (no Docker or engine imports)."""
from __future__ import annotations

from app.core.config import get_settings


def generated_cert_status() -> str:
    """HTTPS state of generated <slug>.<DEPLOYMENT_BASE_DOMAIN> hostnames on this installation:
    edge = TLS terminated by Cloudflare in front of Traefik; requested = Traefik obtains a certificate."""
    s = get_settings()
    if s.deployment_url_scheme != "https":
        return "not_configured"
    return "edge" if s.edge_tls_terminated else "requested"
