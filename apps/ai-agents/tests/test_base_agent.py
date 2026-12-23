"""Tests for language-model setup in the base agent (no network access)."""

import dspy
import pytest

from src.agents.base import BaseAgent, build_lm
from src.config import Settings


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


def test_base_agent_configures_dspy_without_network():
    agent = BaseAgent(model="gpt-test", temperature=0.2)
    assert agent.model == "gpt-test"
    assert isinstance(dspy.settings.lm, dspy.LM)
    assert dspy.settings.lm.model.endswith("/gpt-test")


@pytest.mark.parametrize(
    "module, cls",
    [
        ("src.agents.scout", "ScoutAgent"),
        ("src.agents.draft", "DraftAgent"),
        ("src.agents.validator", "ValidatorAgent"),
    ],
)
def test_agents_construct_without_network(module, cls):
    import importlib

    agent_cls = getattr(importlib.import_module(module), cls)
    assert agent_cls() is not None


def test_offline_rejects_remote_endpoint():
    settings = Settings(openai_base_url="https://example.org/v1")
    with pytest.raises(ValueError, match="local HTTP"):
        settings.use_simllm()


def test_offline_uses_local_endpoint_without_provider_key(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:18080/v1")
    settings = Settings(default_provider="anthropic", openai_api_key="provider-value")
    settings.use_simllm()
    monkeypatch.setattr("src.agents.base.settings", settings)
    lm = build_lm(settings.default_provider, settings.default_model, 0.1, 64)
    assert lm.model == "openai/mentat"
    assert lm.kwargs["api_base"] == "http://127.0.0.1:18080/v1"
    assert lm.kwargs["api_key"] and lm.kwargs["api_key"] != "provider-value"
    assert not lm.cache
