"""SSRF guard for user-supplied git URLs."""
from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse


class UnsafeURLError(ValueError):
    pass


_REPO_PATH = re.compile(r"^/[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+?(\.git)?/?$")


def _is_public_ip(addr: str) -> bool:
    ip = ipaddress.ip_address(addr)
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified)


def validate_git_url(url: str, allowed_hosts: list[str], resolve: bool = True) -> tuple[str, str]:
    """Return (normalized https clone url, "owner/repo"). Raise UnsafeURLError otherwise.

    Only https on an allow-listed host with an owner/repo path is accepted. Credentials,
    ports, query strings and IP-literal hosts are rejected; when ``resolve`` is set, every
    resolved address must be public so DNS tricks cannot reach internal services.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        raise UnsafeURLError("Only https:// repository URLs are supported")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Credentials in repository URLs are not allowed")
    if parsed.port not in (None, 443):
        raise UnsafeURLError("Custom ports are not allowed")
    if parsed.query or parsed.fragment:
        raise UnsafeURLError("Query strings are not allowed")
    host = (parsed.hostname or "").lower()
    try:
        ipaddress.ip_address(host)
        raise UnsafeURLError("IP address hosts are not allowed")
    except ValueError:
        pass
    if host not in allowed_hosts:
        raise UnsafeURLError(f"Host '{host}' is not an allowed git provider")
    if not _REPO_PATH.match(parsed.path):
        raise UnsafeURLError("URL must point to a repository: https://host/owner/repo")
    if resolve:
        try:
            infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise UnsafeURLError(f"Could not resolve {host}") from exc
        if not infos or not all(_is_public_ip(i[4][0]) for i in infos):
            raise UnsafeURLError("Repository host resolves to a non-public address")
    path = parsed.path.rstrip("/").removesuffix(".git")
    return f"https://{host}{path}.git", path.lstrip("/")
