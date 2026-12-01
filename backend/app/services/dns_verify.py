"""Custom-domain ownership verification via a DNS TXT record."""
from __future__ import annotations

from typing import Callable


def _resolve_txt(name: str) -> list[str]:
    import dns.exception
    import dns.resolver

    try:
        answers = dns.resolver.resolve(name, "TXT", lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout):
        return []
    return [b"".join(r.strings).decode(errors="replace") for r in answers]


def _resolve_cname(name: str) -> str | None:
    import dns.exception
    import dns.resolver

    try:
        answers = dns.resolver.resolve(name, "CNAME", lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout):
        return None
    return str(answers[0].target).rstrip(".").lower()


# Swappable in tests.
RESOLVE_TXT: Callable[[str], list[str]] = _resolve_txt
RESOLVE_CNAME: Callable[[str], str | None] = _resolve_cname


def check(hostname: str, token: str, cname_target: str) -> dict:
    txt_ok = token in RESOLVE_TXT(f"_rover-challenge.{hostname}")
    cname = RESOLVE_CNAME(hostname)
    return {"txt_verified": txt_ok, "cname": cname,
            "cname_ok": bool(cname_target) and cname == cname_target.lower().rstrip(".")}
