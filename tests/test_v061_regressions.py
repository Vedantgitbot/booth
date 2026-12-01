"""v0.6.1 regressions: gaps found with qikly --score (0.6.7) on core.py."""
import pytest
from booth.core import (
    _attempt_from_parsed,
    _coerce_ambiguous,
    _exceeds_json_nesting_limit,
    _validate_args,
)


@pytest.mark.parametrize("raw, expected", [
    ("true", True), ("TRUE", True), ("True", True), (" True ", True),
    ("false", False), ("FALSE", False), ("False", False), (" False ", False),
])
def test_coerce_ambiguous_ignores_case_and_whitespace(raw, expected):
    assert _coerce_ambiguous(raw) is expected


@pytest.mark.parametrize("parsed", [{"answer": "x"}, {"confidence": 0.9}])
def test_attempt_needs_both_answer_and_confidence(parsed):
    attempt, error = _attempt_from_parsed(parsed, "raw")
    assert attempt is None
    assert "missing the required" in error


@pytest.mark.parametrize("bad", ["1", 1.5])
def test_validate_args_rejects_non_int_max_retries(bad):
    with pytest.raises(TypeError, match="max_retries must be an int"):
        _validate_args(0.5, bad)


def test_nesting_depth_returns_to_zero_after_a_closed_pair():
    # Depth is 0 again after "[]", so two more opens are within limit=2.
    assert _exceeds_json_nesting_limit("[]" + "[" * 2, limit=2) is False
    assert _exceeds_json_nesting_limit("[]" + "[" * 1024) is False


def test_nesting_depth_is_not_raised_by_stray_closing_brackets():
    # A stray close must leave depth at 0, not push it up.
    assert _exceeds_json_nesting_limit("]" + "[" * 2, limit=2) is False
    assert _exceeds_json_nesting_limit("]" + "[" * 1024) is False