"""Unit tests for mapping draft_data to Market, outcome and source fields (#22)."""

from datetime import UTC, datetime

import pytest

from src.api.v1.curator import market_fields_from_draft
from src.models.market import MarketState


def test_maps_deadline_and_open_time_to_aware_datetimes():
    market, _, _ = market_fields_from_draft(
        {
            "question_text": "Will it rain?",
            "proposed_open": "2026-01-05T09:30:00",
            "resolution_deadline": "2026-02-01T12:00:00Z",
        }
    )

    assert market["open_at"] == datetime(2026, 1, 5, 9, 30, tzinfo=UTC)
    assert market["resolution_deadline"] == datetime(2026, 2, 1, 12, 0, tzinfo=UTC)
    assert market["open_at"].tzinfo is not None
    assert market["resolution_deadline"].tzinfo is not None


def test_missing_optional_fields_use_defaults():
    market, outcomes, sources = market_fields_from_draft({"question_text": "Any question?"})

    assert market["question_text"] == "Any question?"
    assert market["topic_tags"] == []
    assert market["creator_stake"] == 0
    assert market["trading_fee_bps"] == 200
    assert market["dispute_window_hours"] == 72
    assert market["open_at"] is None
    assert market["resolution_deadline"] is None
    assert market["state"] == MarketState.PENDING_LAUNCH
    assert outcomes == []
    assert sources == []


@pytest.mark.parametrize("count", [2, 3, 10])
def test_start_probabilities_sum_to_100(count):
    draft = {
        "question_text": "How many?",
        "outcomes": [{"label": f"O{i}"} for i in range(count)],
    }

    _, outcomes, _ = market_fields_from_draft(draft)

    assert len(outcomes) == count
    assert sum(o["current_probability"] for o in outcomes) == pytest.approx(100)
    assert sum(o["current_price"] for o in outcomes) == pytest.approx(1)
    assert all(o["current_probability"] == pytest.approx(100 / count) for o in outcomes)
    assert all(o["current_price"] == pytest.approx(1 / count) for o in outcomes)


def test_outcomes_keep_draft_order_and_default_display_order():
    draft = {
        "question_text": "Ordered?",
        "outcomes": [
            {"label": "First", "payout_weight": 1.5},
            {"label": "Second", "display_order": 7},
            {"label": "Third"},
        ],
    }

    _, outcomes, _ = market_fields_from_draft(draft)

    assert [o["label"] for o in outcomes] == ["First", "Second", "Third"]
    assert [o["display_order"] for o in outcomes] == [0, 7, 2]
    assert outcomes[0]["payout_weight"] == 1.5
    assert outcomes[1]["payout_weight"] == 1.0


def test_resolution_sources_are_mapped_with_defaults():
    draft = {
        "question_text": "Resolved?",
        "resolution_sources": [
            {"source_url": "https://example.com/data", "priority": 2},
            {
                "source_url": "https://example.org/feed",
                "source_type": "rss",
                "priority": 0,
                "expected_data_pattern": "item",
                "min_confirmations": 3,
            },
        ],
    }

    _, _, sources = market_fields_from_draft(draft)

    assert sources == [
        {
            "source_url": "https://example.com/data",
            "source_type": "api",
            "priority": 2,
            "expected_data_pattern": None,
            "min_confirmations": 1,
        },
        {
            "source_url": "https://example.org/feed",
            "source_type": "rss",
            "priority": 0,
            "expected_data_pattern": "item",
            "min_confirmations": 3,
        },
    ]
