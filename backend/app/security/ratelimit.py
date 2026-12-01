"""Fixed-window rate limiter. Uses Redis when reachable so limits hold across API replicas;
falls back to process memory (single instance / tests)."""
from __future__ import annotations

import threading
import time

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_lock = threading.Lock()
_memory: dict[str, tuple[int, float]] = {}
_redis = None
_redis_checked = False


def _get_redis():
    global _redis, _redis_checked
    if not _redis_checked:
        _redis_checked = True
        try:
            import redis

            client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
            client.ping()
            _redis = client
        except Exception:
            _redis = None
    return _redis


def reset() -> None:
    with _lock:
        _memory.clear()


def hit(key: str, limit: int, window_s: int = 60) -> bool:
    """Return True if allowed."""
    r = _get_redis()
    if r is not None:
        try:
            bucket = f"rl:{key}:{int(time.time() // window_s)}"
            count = r.incr(bucket)
            if count == 1:
                r.expire(bucket, window_s)
            return count <= limit
        except Exception:
            pass
    now = time.time()
    with _lock:
        count, reset_at = _memory.get(key, (0, now + window_s))
        if now >= reset_at:
            count, reset_at = 0, now + window_s
        count += 1
        _memory[key] = (count, reset_at)
        return count <= limit


def client_ip(request: Request) -> str:
    """The caller's address. Behind Cloudflare (TRUST_CLOUDFLARE_HEADERS), CF-Connecting-IP is the
    visitor as Cloudflare saw it; X-Forwarded-For can be prefixed by the client and is not used."""
    if get_settings().trust_cloudflare_headers:
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf[:64]
    return request.client.host if request.client else "unknown"


def limit_auth(request: Request) -> None:
    limit = get_settings().rate_limit_auth_per_minute
    if not hit(f"auth:{client_ip(request)}:{request.url.path}", limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in a minute.")
