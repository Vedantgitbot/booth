"""Regression tests for avoiding quadratic decode scans (#65)."""

import json

import booth
from booth.core import (
    _MAX_FAILED_DECODE_ATTEMPTS,
    _iter_top_level_objects,
    _looks_like_json_object_start,
)

VALID_EARLY = '{"answer": "early", "confidence": 0.9}'
VALID_FINAL = '{"answer": "final", "confidence": 0.9}'


def _count_raw_decodes(monkeypatch):
    calls = 0
    original = json.JSONDecoder.raw_decode

    def counting_raw_decode(self, s, idx=0):
        nonlocal calls
        calls += 1
        return original(self, s, idx)

    monkeypatch.setattr(json.JSONDecoder, "raw_decode", counting_raw_decode)
    return lambda: calls


def test_unterminated_string_with_many_braces_does_single_decode(monkeypatch):
    get_calls = _count_raw_decodes(monkeypatch)
    raw = '{"a":"' + "{" * 200_000

    result = booth.check(lambda prompt: raw, "q", max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.attempts[0].parse_ok is False
    assert get_calls() == 1


def test_many_malformed_quoted_openers_caps_decode_attempts(monkeypatch):
    get_calls = _count_raw_decodes(monkeypatch)
    # Depth stays <= 1 (bypasses nesting guard), yet every '{' is followed by '"'.
    raw = '{"x":!}' * 5_000

    result = booth.check(lambda prompt: raw, "q", max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert get_calls() == _MAX_FAILED_DECODE_ATTEMPTS


def test_repeated_malformed_objects_caps_decode_attempts(monkeypatch):
    get_calls = _count_raw_decodes(monkeypatch)
    unit = '{"a":' * 100 + "!" + "}" * 100
    raw = unit * 20

    result = booth.check(lambda prompt: raw, "q", max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert get_calls() == _MAX_FAILED_DECODE_ATTEMPTS


def test_failed_decode_cap_exact_boundary(monkeypatch):
    # Just below the cap: the trailing valid JSON object is still found.
    get_calls = _count_raw_decodes(monkeypatch)
    below = '{"x":!' * (_MAX_FAILED_DECODE_ATTEMPTS - 1) + VALID_FINAL
    r_below = booth.check(lambda prompt: below, "q", max_retries=0)
    assert r_below.status == booth.ACCEPTED
    assert r_below.answer == "final"
    assert get_calls() == _MAX_FAILED_DECODE_ATTEMPTS

    # At the cap: scanning stops before reaching the trailing valid JSON object.
    get_calls_at = _count_raw_decodes(monkeypatch)
    at_cap = '{"x":!' * _MAX_FAILED_DECODE_ATTEMPTS + VALID_FINAL
    r_at = booth.check(lambda prompt: at_cap, "q", max_retries=0)
    assert r_at.status == booth.UNCERTAIN
    assert r_at.method == "parse_failure"
    assert get_calls_at() == _MAX_FAILED_DECODE_ATTEMPTS
    assert r_at.attempts[0].error == (
        f"JSON scan stopped after {_MAX_FAILED_DECODE_ATTEMPTS} failed decode attempts"
    )

    # Below the cap with no valid JSON object: keeps the standard parse error.
    get_calls_normal = _count_raw_decodes(monkeypatch)
    r_normal = booth.check(
        lambda prompt: '{"x":!' * (_MAX_FAILED_DECODE_ATTEMPTS - 1), "q", max_retries=0
    )
    assert r_normal.status == booth.UNCERTAIN
    assert r_normal.method == "parse_failure"
    assert get_calls_normal() == _MAX_FAILED_DECODE_ATTEMPTS - 1
    assert r_normal.attempts[0].error == "no candidate contained a valid JSON object"


def test_looks_like_json_object_start_handles_whitespace_and_empty_object():
    assert _looks_like_json_object_start('{"a": 1}', 0) is True
    assert _looks_like_json_object_start('{ \t\n\r "a": 1}', 0) is True
    assert _looks_like_json_object_start("{}", 0) is True
    assert _looks_like_json_object_start("{ \n }", 0) is True
    assert _looks_like_json_object_start("{", 0) is False
    assert _looks_like_json_object_start("{1}", 0) is False
    assert _looks_like_json_object_start("{{", 0) is False


def test_last_valid_top_level_object_wins_with_stray_braces():
    raw = "Note: {a} and {b}\n" + VALID_EARLY + "\n{broken\n" + VALID_FINAL
    result = booth.check(lambda prompt: raw, "q", max_retries=0)
    assert result.status == booth.ACCEPTED
    assert result.answer == "final"
    assert len(list(_iter_top_level_objects(raw))) == 2
