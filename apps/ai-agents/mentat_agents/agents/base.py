"""Base agent class for DSPy-based agents."""

import dspy
from loguru import logger

from mentat_agents.config import get_settings

settings = get_settings()


def build_lm(
    provider: str,
    model: str,
    temperature: float,
    max_tokens: int,
) -> "dspy.LM":
    """Build a DSPy language model client.

    DSPy 2.5 introduced a single LiteLLM-backed ``dspy.LM("<provider>/<model>")``
    client, and later releases removed the old ``dspy.OpenAI`` / ``dspy.Claude``
    classes, so agents built on them failed with ``AttributeError`` on a
    fresh install.
    """
    options = {}
    if provider == "openai":
        api_key = settings.openai_api_key
        if settings.openai_base_url:
            options["api_base"] = settings.openai_base_url
            if not api_key:
                # Supply a non-secret placeholder so the SDK never inherits a provider key.
                api_key = "unused"
                options.update(cache=False, num_retries=0)
    elif provider == "anthropic":
        api_key = settings.anthropic_api_key
    else:
        raise ValueError(f"Unsupported provider: {provider}")

    return dspy.LM(
        f"{provider}/{model}",
        api_key=api_key or None,
        temperature=temperature,
        max_tokens=max_tokens,
        **options,
    )


class BaseAgent:
    """Base class for all Mentat AI agents."""

    def __init__(self, model: str | None = None, temperature: float | None = None):
        """Initialize agent with language model."""
        self.model = model or settings.default_model
        self.temperature = temperature or settings.temperature

        # Initialize DSPy language model
        self._setup_lm()

        logger.info(f"Initialized {self.__class__.__name__} with model {self.model}")

    def _setup_lm(self):
        """Set up the language model based on provider."""
        self.lm = build_lm(
            provider=settings.default_provider,
            model=self.model,
            temperature=self.temperature,
            max_tokens=settings.max_tokens,
        )

    def _chain_of_thought(self, signature: type[dspy.Signature]) -> dspy.ChainOfThought:
        """Bind the model locally because DSPy global configuration is task-specific."""
        predictor = dspy.ChainOfThought(signature)
        predictor.set_lm(self.lm)
        return predictor

    def run(self, *args, **kwargs):
        """Run the agent. Override in subclasses."""
        raise NotImplementedError("Subclasses must implement run()")


class ChainOfThought(dspy.Signature):
    """Generic chain of thought signature."""

    context = dspy.InputField(desc="Context and background information")
    question = dspy.InputField(desc="Question or task to complete")
    reasoning = dspy.OutputField(desc="Step-by-step reasoning")
    answer = dspy.OutputField(desc="Final answer or result")
