"""Tests for language-model setup in the base agent (no network access)."""

import dspy
import pytest

from mentat_agents.agents.base import BaseAgent, build_lm
from mentat_agents.agents.scout import ScoutAgent
from mentat_agents.config import Settings


def test_build_lm_openai_uses_provider_prefixed_model():
    lm = build_lm(provider="openai", model="gpt-test", temperature=0.1, max_tokens=64)
    assert isinstance(lm, dspy.LM)
    assert lm.model == "openai/gpt-test"


def test_build_lm_anthropic_uses_provider_prefixed_model():
    lm = build_lm(provider="anthropic", model="claude-test", temperature=0.1, max_tokens=64)
    assert lm.model == "anthropic/claude-test"


def test_build_lm_rejects_unknown_provider():
    with pytest.raises(ValueError, match="Unsupported provider"):
        build_lm(provider="nope", model="x", temperature=0.1, max_tokens=64)


def test_base_agent_builds_lm_without_network():
    agent = BaseAgent(model="gpt-test", temperature=0.2)
    assert agent.model == "gpt-test"
    assert isinstance(agent.lm, dspy.LM)
    assert agent.lm.model.endswith("/gpt-test")


@pytest.mark.parametrize(
    "module, cls",
    [
        ("mentat_agents.agents.scout", "ScoutAgent"),
        ("mentat_agents.agents.draft", "DraftAgent"),
        ("mentat_agents.agents.validator", "ValidatorAgent"),
    ],
)
def test_agents_construct_without_network(module, cls):
    import importlib

    agent_cls = getattr(importlib.import_module(module), cls)
    assert agent_cls() is not None


def test_scout_keeps_its_model_when_another_request_initializes():
    first = ScoutAgent()
    second = ScoutAgent()

    assert first.researcher.get_lm() is first.lm
    assert second.researcher.get_lm() is second.lm
    assert first.lm is not second.lm


def test_offline_rejects_remote_endpoint():
    settings = Settings(openai_base_url="https://example.org/v1")
    with pytest.raises(ValueError, match="local HTTP"):
        settings.use_simllm()


def test_offline_uses_local_endpoint_without_provider_key(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:18080/v1")
    settings = Settings(default_provider="anthropic", openai_api_key="provider-value")
    settings.use_simllm()
    monkeypatch.setattr("mentat_agents.agents.base.settings", settings)
    lm = build_lm(settings.default_provider, settings.default_model, 0.1, 64)
    assert lm.model == "openai/mentat"
    assert lm.kwargs["api_base"] == "http://127.0.0.1:18080/v1"
    assert lm.kwargs["api_key"] and lm.kwargs["api_key"] != "provider-value"
    assert not lm.cache
