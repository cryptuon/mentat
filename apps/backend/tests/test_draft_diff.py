"""Unit tests for draft field change calculation (#71)."""

from src.api.v1.curator import calculate_draft_changes


def test_added_null_field_is_reported():
    changes = calculate_draft_changes({}, {"fallback_logic": None})

    assert changes == [
        {
            "field": "fallback_logic",
            "old_value": None,
            "new_value": None,
            "change_type": "added",
        }
    ]


def test_changed_to_null_is_modified():
    changes = calculate_draft_changes({"fallback_logic": "old"}, {"fallback_logic": None})

    assert changes == [
        {
            "field": "fallback_logic",
            "old_value": "old",
            "new_value": None,
            "change_type": "modified",
        }
    ]


def test_removed_null_field_is_reported():
    changes = calculate_draft_changes({"fallback_logic": None}, {})

    assert changes == [
        {
            "field": "fallback_logic",
            "old_value": None,
            "new_value": None,
            "change_type": "removed",
        }
    ]


def test_identical_drafts_have_no_changes():
    data = {"question_text": "Q?", "fallback_logic": None}

    assert calculate_draft_changes(data, dict(data)) == []
