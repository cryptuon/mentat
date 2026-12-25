"""Rate limiting and AI generation request limits (#25)."""

from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from src.api.v1.ai_generation import MarketTopicRequest
from src.api.v1.auth import get_challenge_store
from src.config import Settings, get_settings
from src.main import app
from src.middleware.auth import get_current_user
from src.middleware.rate_limit import InMemoryRateLimitBackend, RateLimiter, get_rate_limiter


class FakeChallengeStore:
    def __init__(self):
        self.entries: dict[str, tuple[str, int]] = {}

    async def save(self, key: str, value: str, ttl_seconds: int) -> None:
        self.entries[key] = (value, ttl_seconds)

    async def get(self, key: str) -> str | None:
        entry = self.entries.get(key)
        return entry[0] if entry else None

    async def consume(self, key: str) -> bool:
        return self.entries.pop(key, None) is not None


class FailingBackend:
    async def increment(self, key: str, window_seconds: int) -> tuple[int, int]:
        raise ConnectionError("redis down")


@pytest.fixture
async def client():
    limiter = RateLimiter()
    app.dependency_overrides[get_challenge_store] = lambda: FakeChallengeStore()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, rate_limit_per_minute=1, ai_generation_per_hour=1
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def test_in_memory_rate_limiter_allows_then_blocks():
    limiter = RateLimiter(InMemoryRateLimitBackend())
    assert (await limiter.check("key", 2, 60)).allowed
    assert (await limiter.check("key", 2, 60)).allowed
    blocked = await limiter.check("key", 2, 60)
    assert not blocked.allowed
    assert blocked.retry_after >= 1
    assert (await limiter.check("other-key", 2, 60)).allowed


async def test_failed_backend_falls_back_to_memory():
    limiter = RateLimiter(FailingBackend())
    assert (await limiter.check("key", 1, 60)).allowed
    assert not (await limiter.check("key", 1, 60)).allowed


async def test_auth_endpoint_returns_429_with_retry_after(client):
    body = {"wallet_address": "1" * 32}
    first = await client.post("/api/v1/auth/challenge", json=body)
    assert first.status_code == 200, first.text

    second = await client.post("/api/v1/auth/challenge", json=body)
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) >= 1


async def test_ai_generation_is_limited_per_user(client):
    limiter = RateLimiter()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-1")
    await limiter.check("ai-generation:user-1", 1, 3600)

    response = await client.post(
        "/api/v1/ai/generate-draft", json={"topic": {"category": "weather"}}
    )

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


async def test_generate_draft_rejects_oversized_topic_with_422(client):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-1")
    response = await client.post(
        "/api/v1/ai/generate-draft", json={"topic": {"context": "x" * 2001}}
    )
    assert response.status_code == 422


def test_market_topic_request_bounds_context_and_keywords():
    MarketTopicRequest.model_validate({"topic": {"category": "weather", "keywords": ["rain"]}})
    with pytest.raises(ValidationError):
        MarketTopicRequest.model_validate({"topic": {"context": "x" * 2001}})
    with pytest.raises(ValidationError):
        MarketTopicRequest.model_validate({"topic": {"keywords": ["x" * 101]}})
    with pytest.raises(ValidationError):
        MarketTopicRequest.model_validate({"topic": {"keywords": ["a"] * 21}})
