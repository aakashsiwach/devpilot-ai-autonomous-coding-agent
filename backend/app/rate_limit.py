"""Redis-backed fixed-window API rate limiter. Fails closed when enabled."""
from __future__ import annotations

import hashlib
from functools import lru_cache

import redis

from app.core.config import settings


@lru_cache
def _client():
    return redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2)


def allow_request(identity: str) -> tuple[bool, int]:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
    key = f"devpilot:ratelimit:{digest}"
    try:
        client = _client()
        count = int(client.incr(key))
        if count == 1:
            client.expire(key, 60)
        ttl = max(1, int(client.ttl(key)))
        return count <= settings.rate_limit_requests_per_minute, ttl
    except redis.RedisError as exc:
        raise RuntimeError("Rate-limit backend is unavailable; request rejected") from exc
