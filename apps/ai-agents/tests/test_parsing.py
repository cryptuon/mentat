"""Tests for the LLM output helpers in mentat_agents.parsing (no LM, no network)."""

import pytest

from mentat_agents.parsing import parse_bool, parse_score, parse_str_list


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.85, 0.85),
        ("0.85", 0.85),
        (" 0.85. ", 0.85),
        ("85%", 0.85),
        ("8/10", 0.8),
        ("4 / 5", 0.8),
        (1, 1.0),
        ("8", 1.0),
        ("1.5", 1.0),
        ("-0.2", 0.0),
        ("120%", 1.0),
    ],
)
def test_parse_score_reads_and_clamps(value, expected):
    assert parse_score(value) == pytest.approx(expected)


@pytest.mark.parametrize("value", [None, "", "high", "about 0.8", "3/0", True, [0.5]])
def test_parse_score_returns_none_when_unreadable(value):
    assert parse_score(value) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("True.", True),
        ("yes", True),
        ("true\n", True),
        ("**true**", True),
        (True, True),
        ("false", False),
        ("No, it is not appropriate.", False),
        (False, False),
    ],
)
def test_parse_bool_reads_yes_and_no(value, expected):
    assert parse_bool(value) is expected


@pytest.mark.parametrize("value", [None, "", "maybe", "unclear", 1])
def test_parse_bool_returns_none_when_unreadable(value):
    assert parse_bool(value) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('["Vague deadline", "No fallback"]', ["Vague deadline", "No fallback"]),
        ("- Vague deadline\n- No fallback", ["Vague deadline", "No fallback"]),
        ("1. Vague deadline\n2) No fallback", ["Vague deadline", "No fallback"]),
        ('"Deadline is vague"', ["Deadline is vague"]),
        ("Deadline is vague", ["Deadline is vague"]),
        (["a", None, " ", "b"], ["a", "b"]),
    ],
)
def test_parse_str_list_reads_lists(value, expected):
    assert parse_str_list(value) == expected


@pytest.mark.parametrize("value", [None, "", "none", '"none"', "None.", "[]", "null", "N/A"])
def test_parse_str_list_treats_empty_answers_as_no_items(value):
    assert parse_str_list(value) == []


def test_parse_str_list_never_splits_a_string_into_characters():
    assert parse_str_list('"vague"') == ["vague"]
