"""Tests for ScoutAgent._parse_sources with hand-written model output (no LM, no network)."""

import json

import pytest

from mentat_agents.agents.scout import ScoutAgent


@pytest.fixture
def scout():
    return ScoutAgent()


GOOD = {
    "url": "https://api.coingecko.com/api/v3/simple/price",
    "type": "api",
    "reliability": 0.95,
    "verification_method": "zkTLS proof of the HTTPS response",
}


def test_valid_items_are_parsed(scout):
    sources = scout._parse_sources(json.dumps([GOOD]), "reasoning")

    assert len(sources) == 1
    assert sources[0].url == GOOD["url"]
    assert sources[0].reliability_score == pytest.approx(0.95)
    assert sources[0].verification_method == GOOD["verification_method"]


def test_one_malformed_item_is_skipped_and_the_others_kept(scout):
    items = [
        GOOD,
        {"url": "https://example.com/a", "reliability": "high"},
        {"url": "https://example.com/b", "type": "website"},
        {"url": "https://www.reuters.com/", "type": "webpage", "reliability": "80%"},
    ]

    sources = scout._parse_sources(json.dumps(items), "reasoning")

    assert [s.url for s in sources] == [GOOD["url"], "https://www.reuters.com/"]
    assert sources[0].verification_method == GOOD["verification_method"]
    assert sources[1].reliability_score == pytest.approx(0.8)


def test_valid_json_never_falls_back_to_url_extraction(scout):
    items = [{"url": "https://example.com/a", "reliability": "high"}]

    assert scout._parse_sources(json.dumps(items), "reasoning") == []


def test_missing_reliability_uses_the_default(scout):
    sources = scout._parse_sources(json.dumps({"url": "https://example.com/feed"}), "reasoning")

    assert len(sources) == 1
    assert sources[0].reliability_score == pytest.approx(0.8)


def test_items_without_a_url_are_skipped(scout):
    assert scout._parse_sources(json.dumps([{"type": "api"}, "text", 3]), "reasoning") == []


def test_non_json_output_extracts_each_url_once(scout):
    text = "Use https://api.example.com/v1 or https://api.example.com/v1 and https://example.org/x"

    sources = scout._parse_sources(text, "reasoning")

    assert [s.url for s in sources] == ["https://api.example.com/v1", "https://example.org/x"]
    assert all(s.reliability_score == pytest.approx(0.7) for s in sources)


def test_missing_output_returns_no_sources(scout):
    assert scout._parse_sources(None, "reasoning") == []
