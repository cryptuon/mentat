"""Fixed-window rate limiting backed by Redis with an in-memory fallback."""

from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from fastapi import Depends, HTTPException, Request, status
from redis import asyncio as aioredis

from src.config import Settings, get_settings
from src.middleware.auth import get_current_user
from src.models.user import User


class RateLimitBackend(Protocol):
    """Counter backend returning (count, retry_after_seconds)."""

    async def increment(self, key: str, window_seconds: int) -> tuple[int, int]: ...


class InMemoryRateLimitBackend:
    """Process-local fixed-window counters, used in development and for tests."""

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, float]] = {}
        self._lock = asyncio.Lock()

    async def increment(self, key: str, window_seconds: int) -> tuple[int, int]:
        now = time.monotonic()
        async with self._lock:
            if len(self._counts) > 1024:
                expired = [k for k, (_, reset) in self._counts.items() if reset <= now]
                for expired_key in expired:
                    self._counts.pop(expired_key, None)
            count, reset_at = self._counts.get(key, (0, now + window_seconds))
            if now >= reset_at:
                count, reset_at = 0, now + window_seconds
            count += 1
            self._counts[key] = (count, reset_at)
            retry_after = max(1, math.ceil(reset_at - now))
        return count, retry_after


class RedisRateLimitBackend:
    """Redis-backed fixed-window counters using INCR and key expiry."""

    _INCR_SCRIPT = """
    local count = redis.call('INCR', KEYS[1])
    if count == 1 then
        redis.call('EXPIRE', KEYS[1], ARGV[1])
    end
    return {count, redis.call('TTL', KEYS[1])}
    """

    def __init__(self, redis_url: str, client=None) -> None:
        self._client = client or aioredis.from_url(
            redis_url, encoding="utf-8", decode_responses=True
        )

    async def increment(self, key: str, window_seconds: int) -> tuple[int, int]:
        redis_key = f"rate_limit:{key}"
        count, ttl = await self._client.eval(self._INCR_SCRIPT, 1, redis_key, window_seconds)
        retry_after = int(ttl) if int(ttl) > 0 else window_seconds
        return int(count), max(1, retry_after)


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after: int = 0


class RateLimiter:
    """Checks a key against a limit, falling back to memory if the backend fails."""

    def __init__(self, backend: RateLimitBackend | None = None) -> None:
        self._backend = backend
        self._fallback = InMemoryRateLimitBackend()

    async def check(self, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        if limit <= 0:
            return RateLimitDecision(allowed=True)
        if self._backend is None:
            count, retry_after = await self._fallback.increment(key, window_seconds)
        else:
            try:
                count, retry_after = await self._backend.increment(key, window_seconds)
            except Exception:
                count, retry_after = await self._fallback.increment(key, window_seconds)
        if count > limit:
            return RateLimitDecision(allowed=False, retry_after=max(1, retry_after))
        return RateLimitDecision(allowed=True)


@lru_cache
def get_rate_limiter() -> RateLimiter:
    """Shared rate limiter: in memory in development, Redis elsewhere (with fallback)."""
    settings = get_settings()
    backend: RateLimitBackend | None = None
    if settings.environment != "development":
        backend = RedisRateLimitBackend(settings.redis_url)
    return RateLimiter(backend)


async def _enforce(limiter: RateLimiter, key: str, limit: int, window_seconds: int) -> None:
    decision = await limiter.check(key, limit, window_seconds)
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(decision.retry_after)},
        )


async def rate_limit_auth(
    request: Request,
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> None:
    """Limit auth requests per client address."""
    client_ip = request.client.host if request.client else "unknown"
    await _enforce(limiter, f"auth:{client_ip}", settings.rate_limit_per_minute, 60)


async def rate_limit_ai_generation(
    current_user: User = Depends(get_current_user),
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> None:
    """Limit AI draft generation per user."""
    await _enforce(
        limiter,
        f"ai-generation:{current_user.id}",
        settings.ai_generation_per_hour,
        3600,
    )
