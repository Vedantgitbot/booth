"""Tests closing gaps found by qikly 0.7.0 in the v0.6.2 code, plus the id-reuse regression."""
import asyncio
import json

import booth
from booth.core import (
    Attempt,
    _duplicate_keys_error,
    _exceeds_json_nesting_limit,
    _parse_response,
)


# --- nested duplicate keys must not reject a clean top-level object -------------

def test_nested_overwritten_duplicate_does_not_reject_top_level():
    raw = '{"answer": "x", "confidence": 0.9, "meta": {"a": {"x": 1, "x": 2}, "a": 3}}'
    attempt = _parse_response(raw)
    assert attempt.parse_ok is True
    assert attempt.answer == "x"


def test_deeper_nested_overwritten_duplicate_is_ignored():
    raw = '{"answer": "x", "confidence": 0.9, "m": {"a": {"b": {"x": 1, "x": 2}, "b": 3}}}'
    assert _parse_response(raw).parse_ok is True


def test_top_level_duplicate_still_rejected_when_nested_one_exists():
    raw = ('{"answer": "x", "answer": "y", "confidence": 0.9, '
           '"meta": {"a": {"x": 1, "x": 2}, "a": 3}}')
    attempt = _parse_response(raw)
    assert attempt.parse_ok is False
    assert attempt.error == "JSON object has duplicate keys: 'answer'"


# --- DEFAULT_MAX_RETRIES (qikly: line 37) ---------------------------------------

def test_default_max_retries_is_one():
    assert booth.DEFAULT_MAX_RETRIES == 1


def _low_confidence_reply():
    return json.dumps({"answer": "x", "confidence": 0.1})


def test_check_defaults_make_exactly_two_calls():
    calls = []

    def llm(prompt):
        calls.append(prompt)
        return _low_confidence_reply()

    result = booth.check(llm, "q")
    assert len(calls) == 2
    assert result.status == booth.UNCERTAIN
    assert result.method == "confidence"


def test_acheck_defaults_make_exactly_two_calls():
    calls = []

    async def llm(prompt):
        calls.append(prompt)
        return _low_confidence_reply()

    asyncio.run(booth.acheck(llm, "q"))
    assert len(calls) == 2


# --- Attempt default (qikly: line 121) ------------------------------------------

def test_bare_attempt_defaults_to_passed_validation():
    attempt = Attempt(raw_text="r", answer=None, confidence=None, parse_ok=False)
    assert attempt.passed_validation is True
    assert attempt.validation_error is None


# --- nesting counter (qikly: lines 373, 377, 389) -------------------------------

def test_nesting_counter_empty_string_does_not_leave_string_mode():
    assert _exceeds_json_nesting_limit('"" ' + "[" * 4, limit=3) is True


def test_nesting_counter_escaped_quote_does_not_end_string():
    assert _exceeds_json_nesting_limit('"a\\"b" ' + "[" * 4, limit=3) is True


def test_nesting_counter_closing_bracket_decrements_by_one():
    assert _exceeds_json_nesting_limit("[[][[", limit=2) is True
    assert _exceeds_json_nesting_limit("[[][", limit=2) is False


# --- duplicate-keys message (qikly: lines 395-396) ------------------------------

def test_duplicate_keys_error_single_key():
    assert _duplicate_keys_error(("confidence",)) == "JSON object has duplicate keys: 'confidence'"


def test_duplicate_keys_error_five_keys_has_no_ellipsis():
    msg = _duplicate_keys_error(tuple("abcde"))
    assert msg == "JSON object has duplicate keys: 'a', 'b', 'c', 'd', 'e'"


def test_duplicate_keys_error_six_keys_shows_five_then_ellipsis():
    msg = _duplicate_keys_error(tuple("abcdef"))
    assert msg == "JSON object has duplicate keys: 'a', 'b', 'c', 'd', 'e', ..."


def test_duplicate_keys_error_truncates_long_key_at_sixty_characters():
    msg = _duplicate_keys_error(("k" * 100,))
    assert msg == "JSON object has duplicate keys: " + "'" + "k" * 59


def test_six_duplicated_keys_reach_the_user_message_through_the_parser():
    body = ", ".join(f'"{k}": 1, "{k}": 2' for k in "abcdef")
    raw = '{' + body + ', "answer": "x", "confidence": 0.9}'
    attempt = _parse_response(raw)
    assert attempt.parse_ok is False
    assert attempt.error == "JSON object has duplicate keys: 'a', 'b', 'c', 'd', 'e', ..."
