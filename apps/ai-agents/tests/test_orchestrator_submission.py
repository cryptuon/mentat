"""Offline regression tests for draft creation and auto-submission."""

from unittest.mock import Mock

import httpx
import pytest

from mentat_agents import orchestrator as orchestrator_module
from mentat_agents.orchestrator import MarketCreationOrchestrator
from mentat_agents.types import MarketDraftData, MarketTopic, ValidationResult


def _draft() -> MarketDraftData:
    return MarketDraftData(
        question_text="Will it rain in London tomorrow?",
        summary="Rain in London tomorrow.",
        ai_rationale="Weather data is public and verifiable.",
        outcomes=[{"label": "YES"}, {"label": "NO"}],
        trigger_condition="At least 1mm of rain recorded at Heathrow.",
    )


def _validation(is_valid: bool = True) -> ValidationResult:
    return ValidationResult(
        is_valid=is_valid,
        quality_score=0.9,
        safety_score=0.9,
        clarity_score=0.9,
    )


async def _run(
    monkeypatch,
    handler,
    *,
    auto_submit: bool = True,
    is_valid: bool = True,
    api_key: str | None = "test-key",
):
    monkeypatch.setattr(orchestrator_module.settings, "backend_api_key", api_key)
    orchestrator = MarketCreationOrchestrator()
    await orchestrator.client.aclose()
    orchestrator.client = httpx.AsyncClient(
        base_url="http://backend.test",
        transport=httpx.MockTransport(handler),
    )
    monkeypatch.setattr(orchestrator.scout, "run", Mock(return_value=[Mock()]))
    monkeypatch.setattr(orchestrator.draft, "run", Mock(return_value=_draft()))
    monkeypatch.setattr(orchestrator.validator, "run", Mock(return_value=_validation(is_valid)))
    try:
        return await orchestrator.create_market_draft(
            MarketTopic(category="weather"),
            "user-1",
            auto_submit=auto_submit,
        )
    finally:
        await orchestrator.close()


async def test_auto_submit_creates_then_submits_with_auth(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/api/v1/drafts/":
            return httpx.Response(201, json={"id": "draft-123"})
        if request.url.path == "/api/v1/drafts/draft-123/submit":
            return httpx.Response(200, json={"id": "draft-123", "status": "pending"})
        return httpx.Response(404)

    result = await _run(monkeypatch, handler)

    assert result["success"] is True
    assert result["submitted"] is True
    assert result["draft_id"] == "draft-123"
    assert result["errors"] == []
    assert [r.method for r in requests] == ["POST", "POST"]
    assert [r.url.path for r in requests] == [
        "/api/v1/drafts/",
        "/api/v1/drafts/draft-123/submit",
    ]
    assert [r.headers["authorization"] for r in requests] == [
        "Bearer test-key",
        "Bearer test-key",
    ]


async def test_creation_failure_skips_submission(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(500, json={"detail": "creation failed"})

    result = await _run(monkeypatch, handler)

    assert result["success"] is False
    assert result["submitted"] is False
    assert result["draft_id"] is None
    assert result["errors"]
    assert [r.url.path for r in requests] == ["/api/v1/drafts/"]


async def test_submission_failure_keeps_created_draft_id(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/api/v1/drafts/":
            return httpx.Response(201, json={"id": "draft-123"})
        return httpx.Response(500, json={"detail": "submit failed"})

    result = await _run(monkeypatch, handler)

    assert result["success"] is True
    assert result["submitted"] is False
    assert result["draft_id"] == "draft-123"
    assert any("draft-123" in error for error in result["errors"])
    assert [r.url.path for r in requests] == [
        "/api/v1/drafts/",
        "/api/v1/drafts/draft-123/submit",
    ]


@pytest.mark.parametrize(
    ("auto_submit", "is_valid"),
    [(True, False), (False, True)],
)
async def test_no_submission_without_auto_submit_and_valid_draft(
    monkeypatch, auto_submit, is_valid
):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(500)

    result = await _run(
        monkeypatch,
        handler,
        auto_submit=auto_submit,
        is_valid=is_valid,
    )

    assert result["success"] is True
    assert result["submitted"] is False
    assert result["draft_id"] is None
    assert requests == []
