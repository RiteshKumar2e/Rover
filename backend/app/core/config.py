"""Central configuration. Every infrastructure-specific value comes from the environment."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Tests set ROVER_DISABLE_DOTENV=1 so a developer's personal backend/.env can't change results.
_BACKEND_ENV = None if os.environ.get("ROVER_DISABLE_DOTENV") == "1" else Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    # backend/.env, found regardless of the working directory. Real environment variables win.
    model_config = SettingsConfigDict(env_file=_BACKEND_ENV, extra="ignore")

    environment: str = Field(default="development", alias="ROVER_ENV")
    # Used to sign nothing sensitive on its own; session tokens are random and stored hashed.
    secret_key: str = Field(default="dev-insecure-change-me", alias="ROVER_SECRET_KEY")
    # Fernet key (urlsafe base64, 32 bytes) for encrypting env vars and tokens at rest.
    encryption_key: str = Field(default="", alias="ROVER_ENCRYPTION_KEY")

    # Rover stores everything in Turso: DATABASE_URL=libsql://<db>-<org>.turso.io plus TURSO_AUTH_TOKEN.
    # There is no local database file. Only the test suite (ROVER_ENV=test) uses a throwaway libSQL file.
    database_url: str = Field(default="", validation_alias=AliasChoices("DATABASE_URL", "TURSO_DATABASE_URL"))
    turso_auth_token: str = Field(default="", alias="TURSO_AUTH_TOKEN")
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    # Kept out of REDIS_URL on purpose (no credentials in URLs/config files); added to the URL at load time.
    redis_password: str = Field(default="", alias="REDIS_PASSWORD")

    app_url: str = Field(default="http://localhost:5173", alias="APP_URL")
    api_url: str = Field(default="http://localhost:8000", alias="API_URL")
    cors_origins: str = Field(default="http://localhost:5173", alias="CORS_ORIGINS")

    session_ttl_hours: int = Field(default=24 * 14, alias="SESSION_TTL_HOURS")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    # Redirect plain-HTTP requests (per X-Forwarded-Proto) to HTTPS and send HSTS.
    enforce_https: bool = Field(default=False, alias="ENFORCE_HTTPS")
    # Cloudflare Turnstile. When the secret is set, sign-up and password reset require a token.
    turnstile_secret_key: str = Field(default="", alias="TURNSTILE_SECRET_KEY")
    # Hostnames a Turnstile token may come from (Siteverify's "hostname"). Empty: the hosts of APP_URL
    # and CORS_ORIGINS. Production lists only public hosts, e.g. rover.riteshkr.xyz,app.riteshkr.xyz.
    turnstile_hostnames: str = Field(default="", alias="TURNSTILE_HOSTNAMES")

    # Domains: hostnames are {service-slug}.{DEPLOYMENT_BASE_DOMAIN}. No default production domain.
    deployment_base_domain: str = Field(default="localhost", alias="DEPLOYMENT_BASE_DOMAIN")
    deployment_url_scheme: str = Field(default="http", alias="DEPLOYMENT_URL_SCHEME")
    # Hostname customers point CNAME records at for custom domains.
    custom_domain_target: str = Field(default="", alias="CUSTOM_DOMAIN_CNAME_TARGET")

    # Email: "console" prints links to the API log (development only); "smtp" sends mail.
    email_backend: str = Field(default="console", alias="EMAIL_BACKEND")
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    # Where contact-form messages are emailed (they are always stored in the database).
    contact_inbox: str = Field(default="", alias="CONTACT_INBOX")
    email_from: str = Field(default="Rover <no-reply@localhost>", alias="EMAIL_FROM")
    # Operator alerts: every failed deploy, deploy warning and failed service start/restart of any user
    # is emailed here (comma-separated for several inboxes). Empty turns the alerts off.
    alert_inbox: str = Field(default="", alias="ALERT_INBOX")
    # Rover AI Assistant (Groq). The key stays on the server; empty turns the assistant off (the page says so).
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_MODEL")
    groq_max_tokens: int = Field(default=1500, ge=64, le=8192, alias="GROQ_MAX_TOKENS")
    groq_temperature: float = Field(default=0.2, ge=0.0, le=2.0, alias="GROQ_TEMPERATURE")
    groq_timeout_seconds: float = Field(default=45.0, ge=5.0, le=300.0, alias="GROQ_TIMEOUT_SECONDS")
    groq_api_url: str = Field(default="https://api.groq.com/openai/v1", alias="GROQ_API_URL")
    # Messages per user per 10 minutes, and days a conversation is kept after its last message (0 = forever).
    assistant_rate_limit: int = Field(default=20, ge=1, le=1000, alias="ASSISTANT_RATE_LIMIT")
    assistant_retention_days: int = Field(default=90, ge=0, le=3650, alias="ASSISTANT_RETENTION_DAYS")

    # GitHub App (least privilege: contents:read, metadata:read, commit statuses:write).
    github_app_id: str = Field(default="", alias="GITHUB_APP_ID")
    github_app_slug: str = Field(default="", alias="GITHUB_APP_SLUG")

    @field_validator("github_app_slug")
    @classmethod
    def _app_slug(cls, v: str) -> str:
        # The install link needs the URL slug ("rover-deploy"), not the display name ("Rover Deploy"):
        # github.com/apps/Rover%20Deploy is a 404. GitHub derives the slug the same way.
        return re.sub(r"[^a-z0-9]+", "-", v.strip().lower()).strip("-")
    github_app_private_key: str = Field(default="", alias="GITHUB_APP_PRIVATE_KEY")
    github_webhook_secret: str = Field(default="", alias="GITHUB_WEBHOOK_SECRET")
    github_api_url: str = Field(default="https://api.github.com", alias="GITHUB_API_URL")
    # Optional: the GitHub App's own OAuth client (Iv... id, not the sign-in OAuth app). When set, and the App has
    # "Request user authorization (OAuth) during installation" enabled, Rover proves the person connecting an
    # installation can actually access it on GitHub before linking it to their organization.
    github_app_client_id: str = Field(default="", alias="GITHUB_APP_CLIENT_ID")
    github_app_client_secret: str = Field(default="", alias="GITHUB_APP_CLIENT_SECRET")

    # "Sign in with GitHub" (an OAuth App, or the GitHub App's client id/secret) and Google.
    # Callback URLs: {API_URL}/api/auth/oauth/github/callback and .../google/callback
    github_client_id: str = Field(default="", alias="GITHUB_CLIENT_ID")
    github_client_secret: str = Field(default="", alias="GITHUB_CLIENT_SECRET")
    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")
    # Optional overrides; default is {API_URL}/api/auth/oauth/<provider>/callback. Must match the
    # callback registered with GitHub / Google exactly.
    github_callback_url: str = Field(default="", alias="GITHUB_CALLBACK_URL")
    google_callback_url: str = Field(default="", alias="GOOGLE_CALLBACK_URL")

    # Public git sources: only these hosts may be cloned (SSRF guard).
    allowed_git_hosts: str = Field(default="github.com,gitlab.com,bitbucket.org", alias="ALLOWED_GIT_HOSTS")

    # Region this worker host serves (worker) / fallback default region (API). See docs/regions.md.
    region: str = Field(default="local", alias="ROVER_REGION")

    # Build/runtime plane (worker hosts only).
    worker_work_dir: str = Field(default="/var/lib/rover/builds", alias="ROVER_WORK_DIR")
    traefik_routes_dir: str = Field(default="/etc/traefik/dynamic", alias="TRAEFIK_ROUTES_DIR")
    traefik_container: str = Field(default="rover-traefik", alias="TRAEFIK_CONTAINER")
    # Count the bytes Traefik proxies per service as bandwidth usage (read from its Prometheus metrics).
    meter_bandwidth: bool = Field(default=True, alias="ROVER_METER_BANDWIDTH")
    # Container name of the worker itself; joined to service networks for health checks.
    worker_container: str = Field(default="", alias="ROVER_WORKER_CONTAINER")
    traefik_cert_resolver: str = Field(default="", alias="TRAEFIK_CERT_RESOLVER")
    # True when TLS ends before Traefik (Cloudflare Tunnel): public URLs stay https, but Traefik serves
    # customer routes on plain HTTP with no https redirect (the tunnel would loop on it).
    edge_tls_terminated: bool = Field(default=False, alias="EDGE_TLS_TERMINATED")
    # Trust Cloudflare's CF-Connecting-IP as the client address (rate limits, audit). Enable only when
    # every request arrives through Cloudflare (the API is not reachable directly).
    trust_cloudflare_headers: bool = Field(default=False, alias="TRUST_CLOUDFLARE_HEADERS")
    oci_runtime: str = Field(default="", alias="ROVER_OCI_RUNTIME")  # e.g. runsc (gVisor)
    image_prefix: str = Field(default="rover", alias="ROVER_IMAGE_PREFIX")
    build_timeout_seconds: int = Field(default=1800, alias="BUILD_TIMEOUT_SECONDS")
    # Builds run one at a time by default (a laptop has little CPU/RAM to spare).
    max_concurrent_builds: int = Field(default=1, ge=1, le=8, alias="MAX_CONCURRENT_BUILDS")
    # Dedicated BuildKit builder with memory/CPU caps on a firewalled rvr network (see DockerEngine).
    # Empty = the daemon's default builder (no limits; build steps can reach host services).
    # Platform hostnames redirected by Traefik, "host=url,host=url", e.g. www.example.com=https://rover.example.com.
    platform_redirects: str = Field(default="", alias="PLATFORM_REDIRECTS")
    build_builder: str = Field(default="", alias="ROVER_BUILDER")
    build_memory: str = Field(default="3g", pattern=r"^[0-9]+[kKmMgG]?$", alias="ROVER_BUILD_MEMORY")
    build_cpus: float = Field(default=2.0, gt=0, le=64, alias="ROVER_BUILD_CPUS")
    # Private registry the builder pushes images to; the daemon then pulls only the layers it lacks.
    # Empty = load each image as one tarball (slower: the whole image moves on every build).
    build_registry: str = Field(default="rover-registry", pattern=r"^$|^[a-z0-9][a-z0-9_.-]{0,62}$",
                                alias="ROVER_BUILD_REGISTRY")
    build_registry_port: int = Field(default=5055, ge=1, le=65535, alias="ROVER_BUILD_REGISTRY_PORT")
    # Built images kept per service (current + recent ones for rollbacks); older ones are removed after a deploy.
    image_retention: int = Field(default=3, ge=1, le=50, alias="IMAGE_RETENTION")
    # Days of runtime/build logs and metric samples kept in the database. 0 = keep forever (default): deleting
    # history is the operator's decision. Suggested: logs 14, metrics 7 (the dashboard shows at most 72 h).
    log_retention_days: int = Field(default=0, ge=0, le=3650, alias="LOG_RETENTION_DAYS")
    metrics_retention_days: int = Field(default=0, ge=0, le=3650, alias="METRICS_RETENTION_DAYS")
    # Seconds between writing a new route and stopping the previous container (Traefik reload time).
    route_switch_grace_seconds: float = Field(default=2.0, ge=0, le=30, alias="ROUTE_SWITCH_GRACE_SECONDS")

    # ---- Private beta controls (comma-separated; empty = no restriction) ----------------------------
    # Who may create an account: full emails or "@domain". Applies to password and GitHub/Google sign-up.
    signup_allowlist: str = Field(default="", alias="SIGNUP_ALLOWLIST")
    # Operators of this Rover installation (comma-separated emails). They see the Infrastructure and
    # Administration pages; everyone else only sees their own workspaces.
    platform_admins: str = Field(default="", alias="PLATFORM_ADMINS")
    # Which repositories may be deployed:
    #   authorized (default): any public Git URL, and GitHub repositories the organization's own GitHub App
    #     installation can access (checked live with GitHub on create and on every build).
    #   allowlist: additionally require TRUSTED_REPOS ("owner" or "owner/repo"), for locked-down self-hosting.
    repository_policy: str = Field(default="authorized", pattern="^(authorized|allowlist)$", alias="REPOSITORY_POLICY")
    trusted_repos: str = Field(default="", alias="TRUSTED_REPOS")  # used only with REPOSITORY_POLICY=allowlist
    # Give each live service its own temporary Cloudflare Quick Tunnel URL (no domain needed).
    service_tunnels: bool = Field(default=False, alias="SERVICE_TUNNELS")
    cloudflared_image: str = Field(default="cloudflare/cloudflared:2025.4.0", alias="CLOUDFLARED_IMAGE")
    # Internal metrics address of the Rover app tunnel (docker compose "tunnel" profile).
    tunnel_metrics_url: str = Field(default="http://cloudflared:2000", alias="TUNNEL_METRICS_URL")
    health_check_timeout_seconds: int = Field(default=120, alias="HEALTH_CHECK_TIMEOUT_SECONDS")

    rate_limit_auth_per_minute: int = Field(default=10, alias="RATE_LIMIT_AUTH_PER_MINUTE")
    default_plan_slug: str = Field(default="free", alias="DEFAULT_PLAN_SLUG")

    @model_validator(mode="after")
    def _redis_auth(self) -> "Settings":
        """Combine REDIS_URL (host/port/db only) with REDIS_PASSWORD unless the URL already has credentials.

        ``localhost`` is pinned to ``127.0.0.1``. On Windows ``localhost`` resolves to ``::1`` first; Docker
        publishes Redis on IPv4 only, and a refused ``::1`` connect takes ~2 s there, longer than arq's 1 s
        connect timeout, so every job hand-off timed out ("Job queue unavailable (TimeoutError)") even
        though Redis was up. See docs/DEPLOYMENT_HANDOFF_ROOT_CAUSE.md.
        """
        from urllib.parse import quote, urlsplit, urlunsplit

        parts = urlsplit(self.redis_url)
        if parts.hostname == "localhost":
            netloc = parts.netloc.replace("localhost", "127.0.0.1", 1) if "@" not in parts.netloc else \
                parts.netloc.rsplit("@", 1)[0] + "@" + parts.netloc.rsplit("@", 1)[1].replace("localhost", "127.0.0.1", 1)
            parts = parts._replace(netloc=netloc)
            self.redis_url = urlunsplit(parts)
        if self.redis_password and "@" not in parts.netloc:
            netloc = f":{quote(self.redis_password, safe='')}@{parts.netloc}"
            self.redis_url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
        return self

    @model_validator(mode="after")
    def _turso_only(self) -> "Settings":
        """Refuse to run against anything but Turso/libSQL, so the app can never fall back to a local file."""
        url = self.database_url.strip()
        if self.environment == "test":
            return self
        if not url:
            raise ValueError("DATABASE_URL is not set. Put your Turso URL (libsql://<db>-<org>.turso.io) and "
                             "TURSO_AUTH_TOKEN in backend/.env. Rover does not use a local database.")
        if not url.startswith(("libsql://", "sqlite+libsql://")) or url.startswith("sqlite+libsql:///"):
            raise ValueError(f"DATABASE_URL must be a Turso URL (libsql://...), got '{url.split('://')[0]}://...'. "
                             "Rover does not use a local database. If your shell sets DATABASE_URL or "
                             "ROVER_DISABLE_DOTENV, remove them (PowerShell: Remove-Item Env:DATABASE_URL, "
                             "Env:ROVER_DISABLE_DOTENV) and restart.")
        if not self.turso_auth_token and "auth_token" not in url:
            raise ValueError("TURSO_AUTH_TOKEN is not set. Add it to backend/.env.")
        return self

    @staticmethod
    def _list(value: str) -> list[str]:
        return [v.strip().lower() for v in value.split(",") if v.strip()]

    def signup_allowed(self, email: str) -> bool:
        rules = self._list(self.signup_allowlist)
        email = email.lower()
        return not rules or any(email == r or (r.startswith("@") and email.endswith(r)) for r in rules)

    def is_platform_admin_email(self, email: str) -> bool:
        return email.lower() in self._list(self.platform_admins)

    def repo_trusted(self, full_name: str) -> bool:
        """Operator allowlist. Only consulted with REPOSITORY_POLICY=allowlist; an empty list then allows nothing."""
        if self.repository_policy != "allowlist":
            return True
        rules = self._list(self.trusted_repos)
        name = full_name.lower()
        return any(name == r or name.split("/")[0] == r for r in rules)

    @property
    def github_app_oauth_configured(self) -> bool:
        return bool(self.github_app_client_id and self.github_app_client_secret)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def github_configured(self) -> bool:
        return bool(self.github_app_id and self.github_app_private_key and self.github_webhook_secret)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def turnstile_hostname_list(self) -> list[str]:
        from urllib.parse import urlsplit

        if self.turnstile_hostnames.strip():
            return self._list(self.turnstile_hostnames)
        hosts = [urlsplit(u).hostname for u in [self.app_url, *self.cors_origin_list]]
        return sorted({h.lower() for h in hosts if h})

    @property
    def allowed_git_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.allowed_git_hosts.split(",") if h.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
