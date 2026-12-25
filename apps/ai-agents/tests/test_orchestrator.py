"""Offline regression tests for asynchronous generation."""

from threading import get_ident
from unittest.mock import Mock

import dspy

from mentat_agents import orchestrator as orchestrator_module
from mentat_agents.orchestrator import MarketCreationOrchestrator
from mentat_agents.types import MarketTopic


async def test_generation_runs_agents_off_event_loop(monkeypatch):
    loop_thread = get_ident()
    threads = []

    def record_run(value):
        def run(*args, **kwargs):
            threads.append(get_ident())
            return value

        return run

    orchestrator = MarketCreationOrchestrator()
    monkeypatch.setattr(orchestrator.scout, "run", record_run([Mock()]))
    monkeypatch.setattr(orchestrator.draft, "run", record_run(Mock(question_text="Will it rain?")))
    monkeypatch.setattr(
        orchestrator.validator, "run", record_run(Mock(is_valid=True, quality_score=1.0))
    )
    try:
        result = await orchestrator.create_market_draft(MarketTopic(category="weather"), "user")
    finally:
        await orchestrator.close()

    assert result["success"], result["errors"]
    assert len(threads) == 3
    assert loop_thread not in threads


async def test_result_carries_configured_model_and_metadata(monkeypatch):
    monkeypatch.setattr(orchestrator_module.settings, "default_model", "test-model")
    monkeypatch.setattr(orchestrator_module.settings, "default_provider", "openai")

    orchestrator = MarketCreationOrchestrator()
    monkeypatch.setattr(orchestrator.scout, "run", Mock(return_value=[Mock()]))
    monkeypatch.setattr(
        orchestrator.draft, "run", Mock(return_value=Mock(question_text="Will it rain?"))
    )
    monkeypatch.setattr(
        orchestrator.validator, "run", Mock(return_value=Mock(is_valid=True, quality_score=1.0))
    )
    try:
        result = await orchestrator.create_market_draft(MarketTopic(category="weather"), "user")
    finally:
        await orchestrator.close()

    assert result["success"], result["errors"]
    assert result["ai_model_used"] == "openai/test-model"
    assert result["ai_generation_metadata"] == {
        "provider": "openai",
        "model": "test-model",
        "temperature": orchestrator_module.settings.temperature,
        "dspy_version": dspy.__version__,
    }
