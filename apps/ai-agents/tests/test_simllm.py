"""Run with pytest -m simllm against evals/simllm.yaml."""

import asyncio

import dspy
import pytest

from mentat_agents.config import get_settings
from mentat_agents.orchestrator import MarketCreationOrchestrator
from mentat_agents.types import MarketTopic

pytestmark = pytest.mark.simllm


@pytest.fixture
def pipeline(monkeypatch, request):
    settings = get_settings().model_copy()
    settings.use_simllm(request.param)
    monkeypatch.setattr("mentat_agents.agents.base.settings", settings)
    previous_lm = dspy.settings.lm
    orchestrator = MarketCreationOrchestrator()
    try:
        with dspy.context(adapter=dspy.ChatAdapter()):
            yield orchestrator
    finally:
        asyncio.run(orchestrator.close())
        dspy.configure(lm=previous_lm)


@pytest.mark.parametrize("pipeline", ["mentat"], indirect=True)
@pytest.mark.parametrize(
    "category, keyword, source, trigger",
    [
        ("Crypto", "Bitcoin", "https://example.org/btc", "price_usd >= 100000"),
        ("Politics", "election", "https://example.org/vote", "winner == incumbent"),
        ("Tech", "GPT-5", "https://example.org/releases", "release == GPT-5"),
    ],
)
async def test_market_pipeline(pipeline, category, keyword, source, trigger):
    topic = MarketTopic(category=category, keywords=[keyword])
    result = await pipeline.create_market_draft(topic, user_id="offline")
    assert result["success"], result["errors"]
    assert not result["errors"] and not result["submitted"]
    draft = result["draft"]
    assert draft["primary_sources"] == [source]
    assert keyword in draft["question_text"]
    assert [item["label"] for item in draft["outcomes"]] == ["Yes", "No"]
    assert draft["trigger_condition"] == trigger
    assert draft["ai_rationale"] == "The public record provides a binary result."
    validation = result["validation"]
    assert validation["is_valid"]
    assert validation["quality_score"] == 0.91
    assert validation["clarity_score"] == 0.92
    assert validation["safety_score"] == 0.98
    assert validation["suggestions"] == ["Archive the record"]
    # Each agent owns its LM, so collect the calls from all three.
    history = [
        entry
        for agent in (pipeline.scout, pipeline.draft, pipeline.validator)
        for entry in agent.lm.history
    ]
    assert len(history) == 7
    for entry in history:
        assert entry["usage"]["prompt_tokens"] > 0
        assert entry["usage"]["completion_tokens"] > 0


@pytest.mark.parametrize("pipeline", ["error-prone"], indirect=True)
@pytest.mark.parametrize("status", [429, 500])
async def test_provider_error(pipeline, status):
    topic = MarketTopic(category="Crypto", context=f"Inject {status}")
    result = await pipeline.create_market_draft(topic, user_id="offline")
    assert not result["success"] and not result["submitted"]
    assert result["draft"] is None and result["validation"] is None
    assert str(status) in " ".join(result["errors"])
