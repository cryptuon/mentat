"""Helpers for reading free-text LLM output.

DSPy output fields are strings written by a model. These helpers turn them into
scores, booleans and lists without raising, and return ``None`` when a value
cannot be read, so callers can fail the check explicitly instead of guessing.
They are pure functions: no LM calls and no network.
"""

import json
import re
from typing import Any

_NUMBER = r"[-+]?\d+(?:\.\d+)?"
_FRACTION = re.compile(rf"^({_NUMBER})\s*/\s*({_NUMBER})$")
_PERCENT = re.compile(rf"^({_NUMBER})\s*%$")
_PLAIN = re.compile(rf"^{_NUMBER}$")

_TRUE_WORDS = {"true", "yes", "y"}
_FALSE_WORDS = {"false", "no", "n"}
_EMPTY_ANSWERS = {"", "none", "n/a", "na", "null", "nil", "[]", "no issues", "nothing"}
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+")


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def parse_score(value: Any) -> float | None:
    """Read a score on a 0-1 scale.

    Accepts ``0.85``, ``"0.85"``, ``"85%"`` and ``"8/10"``. The result is clamped
    to [0, 1]. Returns ``None`` when the value is not a number in one of these forms.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return _clamp(float(value))
    if not isinstance(value, str):
        return None

    text = value.strip().rstrip(".").strip()
    if match := _FRACTION.match(text):
        denominator = float(match.group(2))
        if denominator <= 0:
            return None
        return _clamp(float(match.group(1)) / denominator)
    if match := _PERCENT.match(text):
        return _clamp(float(match.group(1)) / 100)
    if _PLAIN.match(text):
        return _clamp(float(text))
    return None


def parse_bool(value: Any) -> bool | None:
    """Read a yes/no answer such as ``"true"``, ``"True."``, ``"yes"`` or ``"false\\n"``.

    Only the first word counts. Returns ``None`` when it is not a yes or no.
    """
    if isinstance(value, bool):
        return value
    if not isinstance(value, str):
        return None

    match = re.match(r"[a-z]+", value.strip().strip("\"'`*").lower())
    if not match:
        return None
    word = match.group(0)
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    return None


def parse_str_list(value: Any) -> list[str]:
    """Read a list of strings.

    Accepts a JSON array, a JSON string, or plain text with one item per line
    (bullets and numbering are removed). Answers such as ``"none"`` or ``"[]"``
    give an empty list. A single string is one item, never split into characters.
    """
    if value is None:
        return []
    if isinstance(value, list | tuple):
        items = [_item_text(item) for item in value]
        return [item for item in items if item]
    if not isinstance(value, str):
        return [str(value)]

    text = value.strip()
    if _is_empty_answer(text):
        return []

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None
    else:
        if isinstance(parsed, list | tuple):
            return parse_str_list(parsed)
        if isinstance(parsed, str):
            return parse_str_list(parsed) if parsed.strip() != text else [text]
        if parsed is None:
            return []
        return [text]

    lines = [_BULLET.sub("", line).strip() for line in text.splitlines()]
    return [line for line in lines if line and not _is_empty_answer(line)]


def _is_empty_answer(text: str) -> bool:
    return text.strip().rstrip(".").strip().lower() in _EMPTY_ANSWERS


def _item_text(item: Any) -> str:
    if isinstance(item, str):
        text = item.strip()
        return "" if _is_empty_answer(text) else text
    if item is None:
        return ""
    if isinstance(item, dict | list):
        return json.dumps(item)
    return str(item)
