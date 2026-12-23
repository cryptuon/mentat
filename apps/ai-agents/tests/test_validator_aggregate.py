"""Tests for ValidatorAgent._aggregate_results with hand-written answers (no LM, no network)."""

import pytest

from mentat_agents.agents.validator import ValidatorAgent
from mentat_agents.types import ValidationResult


@pytest.fixture
def validator():
    return ValidatorAgent()


def quality(**overrides):
    answers = {
        "quality_score": "0.9",
        "clarity_score": "0.85",
        "issues": "[]",
        "suggestions": '["Name the exact data field"]',
        "reasoning": "",
    }
    return answers | overrides


def safety(**overrides):
    answers = {"safety_score": "0.95", "concerns": "[]", "is_appropriate": "true", "reasoning": ""}
    return answers | overrides


def compliance(**overrides):
    answers = {"compliant": "true", "errors": "[]", "warnings": "[]", "reasoning": ""}
    return answers | overrides


def test_clean_answers_pass(validator):
    result = validator._aggregate_results(quality(), safety(), compliance())

    assert isinstance(result, ValidationResult)
    assert result.is_valid
    assert result.errors == []
    assert result.suggestions == ["Name the exact data field"]
    assert result.feedback == "Draft meets all validation criteria"


def test_out_of_range_scores_do_not_crash(validator):
    result = validator._aggregate_results(
        quality(quality_score="8", clarity_score="8/10"), safety(safety_score="95%"), compliance()
    )

    assert result.quality_score == pytest.approx(1.0)
    assert result.clarity_score == pytest.approx(0.8)
    assert result.safety_score == pytest.approx(0.95)
    assert result.is_valid


def test_string_valued_lists_are_not_split_into_characters(validator):
    result = validator._aggregate_results(
        quality(issues='"none"', suggestions="none"),
        safety(concerns="none"),
        compliance(errors="none", warnings='"none"'),
    )

    assert result.errors == []
    assert result.warnings == []
    assert result.suggestions == []
    assert result.is_valid


def test_prose_booleans_are_read(validator):
    result = validator._aggregate_results(
        quality(), safety(is_appropriate="True.\n"), compliance(compliant="yes")
    )

    assert result.is_valid


def test_unreadable_score_fails_the_check_with_an_error(validator):
    result = validator._aggregate_results(quality(quality_score="high"), safety(), compliance())

    assert not result.is_valid
    assert result.quality_score == 0.0
    assert any("could not read quality_score" in error for error in result.errors)
    assert "Quality check answer could not be read" in result.feedback


def test_unreadable_safety_answer_fails_and_keeps_concerns_as_errors(validator):
    result = validator._aggregate_results(
        quality(),
        safety(is_appropriate="unclear", concerns='["Targets a private person"]'),
        compliance(),
    )

    assert not result.is_valid
    assert "Targets a private person" in result.errors
    assert any("could not read is_appropriate" in error for error in result.errors)


def test_not_appropriate_fails_even_without_listed_concerns(validator):
    result = validator._aggregate_results(quality(), safety(is_appropriate="false"), compliance())

    assert not result.is_valid
    assert "Market was judged not appropriate" in result.feedback


def test_appropriate_market_keeps_concerns_as_warnings(validator):
    result = validator._aggregate_results(
        quality(), safety(concerns="- Sensitive topic"), compliance()
    )

    assert result.is_valid
    assert result.warnings == ["Sensitive topic"]


def test_unreadable_compliance_answer_makes_the_draft_invalid(validator):
    result = validator._aggregate_results(
        quality(), safety(), compliance(compliant="It depends on the source")
    )

    assert not result.is_valid
    assert any("Compliance check: could not read compliant" in error for error in result.errors)
    assert "Compliance check answer could not be read" in result.feedback


def test_compliance_errors_reported_in_prose_are_kept(validator):
    result = validator._aggregate_results(
        quality(),
        safety(),
        compliance(compliant="false", errors="The resolution source is behind a paywall"),
    )

    assert not result.is_valid
    assert "The resolution source is behind a paywall" in result.errors
    assert "Market does not comply with standards" in result.feedback


def test_missing_answers_fail_instead_of_crashing(validator):
    result = validator._aggregate_results({}, {}, {})

    assert not result.is_valid
    assert len(result.errors) == 5
