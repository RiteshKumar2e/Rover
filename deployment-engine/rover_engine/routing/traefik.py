"""Traefik routing via container labels (Docker provider)."""
from __future__ import annotations

import re

_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")


def generated_hostname(service_slug: str, base_domain: str) -> str:
    return f"{service_slug}.{base_domain}".lower()


def is_valid_hostname(host: str) -> bool:
    return bool(_HOST_RE.match(host.lower())) or host.lower().endswith(".localhost")


def dynamic_config(service_slug: str, hostnames: list[str], upstream_url: str, tls: bool = False,
                   cert_resolver: str | None = None) -> str:
    """Traefik file-provider YAML for one service. Written atomically by the worker after the
    new container passes its health check, which makes the switch zero-downtime."""
    for h in hostnames:
        if not is_valid_hostname(h):
            raise ValueError(f"Invalid hostname: {h}")
    if not re.fullmatch(r"http://[a-z0-9][a-z0-9_.-]*:\d{1,5}", upstream_url):
        raise ValueError("Invalid upstream URL")
    name = f"svc-{service_slug}"
    rule = " || ".join(f"Host(`{h}`)" for h in hostnames)
    lines = [
        "http:",
        "  routers:",
        f"    {name}:",
        f"      rule: \"{rule}\"",
        f"      service: {name}",
        f"      entryPoints: [{'websecure' if tls else 'web'}]",
    ]
    if tls:
        lines.append("      tls:")
        if cert_resolver:
            lines.append(f"        certResolver: {cert_resolver}")
        else:
            lines.append("        {}")
        # Enforce HTTPS: plain-HTTP requests for the same hosts are permanently redirected.
        lines += [
            f"    {name}-http:",
            f"      rule: \"{rule}\"",
            f"      service: {name}",
            "      entryPoints: [web]",
            f"      middlewares: [{name}-https]",
            "  middlewares:",
            f"    {name}-https:",
            "      redirectScheme:",
            "        scheme: https",
            "        permanent: true",
        ]
    lines += [
        "  services:",
        f"    {name}:",
        "      loadBalancer:",
        "        passHostHeader: true",
        "        servers:",
        f"          - url: \"{upstream_url}\"",
    ]
    return "\n".join(lines) + "\n"


def router_labels(service_slug: str, hostnames: list[str], port: int, network: str,
                  tls: bool = False, cert_resolver: str | None = None) -> dict[str, str]:
    for h in hostnames:
        if not is_valid_hostname(h):
            raise ValueError(f"Invalid hostname: {h}")
    name = f"svc-{service_slug}"
    rule = " || ".join(f"Host(`{h}`)" for h in hostnames)
    labels = {
        "traefik.enable": "true",
        "traefik.docker.network": network,
        f"traefik.http.routers.{name}.rule": rule,
        f"traefik.http.services.{name}.loadbalancer.server.port": str(port),
        "rover.service": service_slug,
    }
    if tls:
        labels[f"traefik.http.routers.{name}.entrypoints"] = "websecure"
        labels[f"traefik.http.routers.{name}.tls"] = "true"
        if cert_resolver:
            labels[f"traefik.http.routers.{name}.tls.certresolver"] = cert_resolver
    else:
        labels[f"traefik.http.routers.{name}.entrypoints"] = "web"
    return labels


def redirect_config(redirects: dict[str, str]) -> str:
    """Traefik file-provider YAML that permanently redirects platform hostnames (e.g. www.<domain>) to a URL,
    keeping the path and query. Served on the ``web`` entrypoint, which the edge tunnel targets."""
    lines = ["http:", "  routers:"]
    middlewares = ["  middlewares:"]
    for i, (host, target) in enumerate(sorted(redirects.items())):
        host = host.lower()
        if not is_valid_hostname(host):
            raise ValueError(f"Invalid hostname: {host}")
        if not re.fullmatch(r"https?://[a-z0-9.-]+(:\d{1,5})?", target.lower().rstrip("/")):
            raise ValueError(f"Invalid redirect target: {target}")
        name = f"platform-redirect-{i}"
        lines += [
            f"    {name}:",
            f"      rule: \"Host(`{host}`)\"",
            "      entryPoints: [web, websecure]",
            f"      middlewares: [{name}]",
            "      service: noop@internal",
            "      priority: 1000",
        ]
        middlewares += [
            f"    {name}:",
            "      redirectRegex:",
            "        regex: \"^https?://[^/]+(.*)\"",
            f"        replacement: \"{target.rstrip('/')}${{1}}\"",
            "        permanent: true",
        ]
    return "\n".join(lines + middlewares) + "\n"
