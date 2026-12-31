"""Exercise the real agent pipeline without a collector or model credentials."""

import sys
from unittest.mock import Mock

import dspy
import pytest
from dspy.utils import DummyLM

from mentat_agents import tracing
from mentat_agents.orchestrator import MarketCreationOrchestrator
from mentat_agents.types import MarketTopic


def dummy_lm():
    answers = [
        dict(sources='[{"url":"https://example.org"}]', recommended_primary="https://example.org"),
        dict(
            question="Will the test pass?",
            summary="Private answer",
            outcomes='[{"label":"Yes"},{"label":"No"}]',
        ),
        dict(
            trigger_condition="Tests pass",
            fallback_logic="Retry",
            invalidation_clause="Unavailable",
        ),
        dict(rationale="Test"),
        dict(quality_score="0.9", clarity_score="0.9", issues="[]", suggestions="[]"),
        dict(safety_score="0.9", concerns="[]", is_appropriate="true"),
        dict(compliant="true", errors="[]", warnings="[]"),
    ]
    return DummyLM(
        [
            {("plan" if "rationale" in answer else "reasoning"): "Test", **answer}
            for answer in answers
        ]
    )


@pytest.mark.parametrize("capture", [False, True])
async def test_draft_trace(monkeypatch, capture):
    pytest.importorskip("opentelemetry.exporter.otlp.proto.http.trace_exporter")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    factory = Mock(return_value=exporter)
    tracing.provider.cache_clear()
    monkeypatch.setattr(
        "opentelemetry.exporter.otlp.proto.http.trace_exporter.OTLPSpanExporter",
        factory,
    )
    settings = tracing.get_settings()
    monkeypatch.setattr(settings, "otel_sdk_disabled", False)
    monkeypatch.setattr(settings, "otel_exporter_otlp_endpoint", "http://localhost:4318")
    monkeypatch.setattr(settings, "otel_service_name", "test-agents")
    monkeypatch.setattr(settings, "otel_instrumentation_genai_capture_message_content", capture)
    # Agents bind their own LM; share one scripted LM so the answers stay in pipeline order.
    lm = dummy_lm()
    monkeypatch.setattr(
        "mentat_agents.agents.base.BaseAgent._setup_lm", lambda self: setattr(self, "lm", lm)
    )
    pipeline = MarketCreationOrchestrator()
    try:
        result = await pipeline.create_market_draft(
            MarketTopic(category="Testing", context="Private prompt"), user_id="tester"
        )
        assert result["success"], result["errors"]
        factory.assert_called_once_with(endpoint="http://localhost:4318/v1/traces")
        tracing.provider().force_flush()
        spans = exporter.get_finished_spans()
    finally:
        await pipeline.close()
        tracing.provider().shutdown()
        tracing.provider.cache_clear()

    (root,) = [s for s in spans if s.parent is None]
    assert root.attributes["job_id"] == result["job_id"]
    assert root.attributes["category"] == "Testing"
    assert root.resource.attributes["service.name"] == "test-agents"
    assert all(s.context.trace_id == root.context.trace_id for s in spans)
    agents = [s for s in spans if s.parent == root.context]
    assert [s.name for s in agents] == ["scout", "draft", "validator"]
    assert agents[-1].attributes["validation.is_valid"] is result["validation"]["is_valid"]
    for agent, count in zip(agents, [1, 3, 3], strict=True):
        calls = [s for s in spans if s.parent == agent.context]
        assert len(calls) == count
        for call in calls:
            assert call.attributes["gen_ai.request.model"] == "dummy"
            assert call.attributes["gen_ai.usage.input_tokens"] == 0
            assert call.attributes["gen_ai.usage.output_tokens"] == 0
            assert call.end_time >= call.start_time
    data = "".join(s.to_json() for s in spans)
    assert ("Private prompt" in data) is capture
    assert ("Private answer" in data) is capture


@pytest.mark.parametrize("disabled", [True, False])
def test_tracing_inactive(monkeypatch, disabled):
    if not disabled:
        monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)
    settings = tracing.get_settings()
    monkeypatch.setattr(settings, "otel_sdk_disabled", disabled)
    monkeypatch.setattr(settings, "otel_exporter_otlp_endpoint", "http://localhost:4318")
    tracing.provider.cache_clear()
    try:
        callbacks = dspy.settings.callbacks
        with tracing.span("create_market_draft") as root:
            assert root is None
            assert dspy.settings.callbacks is callbacks
    finally:
        tracing.provider.cache_clear()
