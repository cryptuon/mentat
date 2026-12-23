"""Scout agent for researching zkTLS-verifiable data sources."""

import json
import re

import dspy
from loguru import logger
from pydantic import ValidationError

from mentat_agents.agents.base import BaseAgent
from mentat_agents.config import get_settings
from mentat_agents.parsing import parse_score
from mentat_agents.types import DataSource, MarketTopic

settings = get_settings()


class SourceResearchSignature(dspy.Signature):
    """Signature for researching data sources."""

    topic = dspy.InputField(desc="Market topic and context")
    category = dspy.InputField(desc="Market category (Politics, Crypto, etc.)")
    requirements = dspy.InputField(
        desc="Requirements for the data source (zkTLS compatible, reliable, etc.)"
    )

    reasoning = dspy.OutputField(desc="Reasoning about suitable data sources")
    sources = dspy.OutputField(
        desc="List of recommended data sources as JSON array with url, type, reliability, verification_method, notes"
    )
    recommended_primary = dspy.OutputField(desc="URL of the most recommended primary source")


class ScoutAgent(BaseAgent):
    """
    Scout agent researches zkTLS-verifiable data sources for market resolution.

    Responsibilities:
    - Identify reliable, verifiable data sources (APIs, official websites)
    - Assess source reliability and zkTLS compatibility
    - Recommend primary and fallback sources
    - Document verification methods
    """

    def __init__(self):
        super().__init__()
        self.researcher = self._chain_of_thought(SourceResearchSignature)

    def run(self, topic: MarketTopic) -> list[DataSource]:
        """
        Research data sources for a given market topic.

        Args:
            topic: Market topic with category, keywords, and context

        Returns:
            List of recommended data sources with reliability scores
        """
        logger.info(f"Scout researching sources for topic: {topic.category}")

        # Build requirements string
        requirements = self._build_requirements(topic)

        # Run DSPy chain of thought
        result = self.researcher(
            topic=topic.context or " ".join(topic.keywords),
            category=topic.category,
            requirements=requirements,
        )

        # Parse and structure results
        sources = self._parse_sources(result.sources, result.reasoning)

        logger.info(f"Scout found {len(sources)} data sources")
        return sources[: settings.scout_max_sources]

    def _build_requirements(self, topic: MarketTopic) -> str:
        """Build requirements string for the LLM."""
        requirements = [
            "Must be zkTLS-verifiable (public APIs with HTTPS, official websites)",
            "Must provide programmatic access (API preferred over webpage scraping)",
            "Must be reliable and authoritative for this topic",
            "Should have historical uptime and credibility",
            "Prefer sources with clear, unambiguous data formats",
        ]

        if topic.category.lower() == "crypto":
            requirements.append("CoinGecko, CoinMarketCap, or exchange APIs preferred")
        elif topic.category.lower() == "politics":
            requirements.append("Official government sites, Reuters, AP News preferred")
        elif topic.category.lower() == "sports":
            requirements.append("Official league APIs, ESPN API preferred")

        return "\n".join(f"- {req}" for req in requirements)

    def _parse_sources(self, sources_json: str, reasoning: str) -> list[DataSource]:
        """
        Parse LLM output into structured DataSource objects.

        The LLM returns sources as a JSON-like string. Each item is read on its
        own: a malformed item is logged and skipped, and the others are kept.
        URLs are pulled out of the raw text only when the output is not JSON.
        """
        if not isinstance(sources_json, str):
            logger.warning(f"Sources output is not text: {type(sources_json).__name__}")
            return []

        try:
            parsed = json.loads(sources_json)
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse sources JSON, extracting URLs instead: {e}")
            return self._extract_urls(sources_json, reasoning)

        if not isinstance(parsed, list):
            parsed = [parsed]

        sources = []
        for index, item in enumerate(parsed):
            source = self._parse_source_item(item)
            if source is None:
                logger.warning(f"Skipping malformed source item {index}: {str(item)[:200]}")
                continue
            sources.append(source)

        return sources

    def _parse_source_item(self, item: object) -> DataSource | None:
        """Build one DataSource from a parsed JSON item, or None if it is malformed."""
        if not isinstance(item, dict):
            return None

        url = item.get("url")
        if not isinstance(url, str) or not url.strip():
            return None

        reliability = item.get("reliability")
        if reliability is None:
            reliability_score = 0.8
        else:
            reliability_score = parse_score(reliability)
            if reliability_score is None:
                return None

        try:
            return DataSource(
                url=url.strip(),
                source_type=item.get("type") or "api",
                reliability_score=reliability_score,
                verification_method=item.get("verification_method"),
                notes=item.get("notes"),
            )
        except ValidationError:
            return None

    def _extract_urls(self, text: str, reasoning: str) -> list[DataSource]:
        """Fallback for output that is not JSON: keep each URL found in the text once."""
        urls = dict.fromkeys(re.findall(r"https?://[^\s<>\"]+", text))
        return [
            DataSource(
                url=url,
                source_type="api",
                reliability_score=0.7,
                notes=f"Extracted from reasoning: {(reasoning or '')[:100]}",
            )
            for url in urls
        ]


# Example usage and testing
if __name__ == "__main__":
    # Configure logging
    logger.add("scout_agent.log", rotation="10 MB")

    # Test the scout agent
    scout = ScoutAgent()

    test_topic = MarketTopic(
        category="Crypto",
        keywords=["Bitcoin", "price", "$100,000"],
        context="Will Bitcoin reach $100,000 by end of 2025?",
    )

    sources = scout.run(test_topic)

    print("\n=== Scout Agent Results ===")
    for i, source in enumerate(sources, 1):
        print(f"\n{i}. {source.url}")
        print(f"   Type: {source.source_type}")
        print(f"   Reliability: {source.reliability_score}")
        if source.verification_method:
            print(f"   Verification: {source.verification_method}")
        if source.notes:
            print(f"   Notes: {source.notes}")
