"""v0.6.2 regressions: duplicate keys, non-finite answers, async validators.

Also pins the boundary Raju Dandigam asked about: a wrong-but-convertible
reply must never come back as an ok result, so unwrap() always raises.
"""
import asyncio
import functools
import json
import warnings

import pytest

import booth
from booth.core import (
    _attempt_from_parsed,
    _iter_top_level_objects_with_pos,
    _parse_response,
)

GOOD = (
    '{"ambiguous": false, "interpretations": [], "chosen_interpretation": null, '
    '"answer": "x", "confidence": 0.9}'
)


def run_check(raw, **kwargs):
    kwargs.setdefault("max_retries", 0)
    return booth.check(lambda p: raw, "q", **kwargs)


def run_acheck(raw, **kwargs):
    kwargs.setdefault("max_retries", 0)

    async def call(p):
        return raw

    return asyncio.run(booth.acheck(call, "q", **kwargs))


# ---------------------------------------------------------------------------
# Duplicate keys: the decoder keeps the last value, so reject instead
# ---------------------------------------------------------------------------

DUPLICATE_REPLIES = [
    # The case from the DEV thread: 0.2 then 0.9.
    '{"ambiguous": false, "interpretations": [], "chosen_interpretation": null, '
    '"answer": "x", "confidence": 0.2, "confidence": 0.9}',
    '{"answer": "a", "answer": "b", "confidence": 0.9}',
    '{"answer": "x", "confidence": 0.9, "ambiguous": true, "ambiguous": false}',
    '{"answer": "x", "confidence": 0.9, "interpretations": [], "interpretations": ["a"]}',
    # A key BOOTH does not read still makes the reply contradict itself.
    '{"answer": "x", "confidence": 0.9, "note": 1, "note": 2}',
]


@pytest.mark.parametrize("raw", DUPLICATE_REPLIES)
def test_duplicate_top_level_key_is_rejected(raw):
    result = run_check(raw)
    assert not result.ok
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert "duplicate keys" in result.attempts[0].error
    with pytest.raises(booth.BoothRejected):
        result.unwrap()


def test_duplicate_key_error_names_the_key():
    result = run_check(DUPLICATE_REPLIES[0])
    assert "'confidence'" in result.attempts[0].error


def test_duplicate_key_error_stays_short_for_long_keys():
    long_key = "k" * 1000
    raw = '{"%s": 1, "%s": 2, "answer": "x", "confidence": 0.9}' % (long_key, long_key)
    error = run_check(raw).attempts[0].error
    assert "duplicate keys" in error
    assert len(error) < 300


def test_duplicate_in_nested_object_is_not_rejected():
    # BOOTH reads only top-level keys, so a repeat inside a nested value
    # cannot change the answer or the confidence.
    raw = '{"answer": "x", "confidence": 0.9, "meta": {"k": 1, "k": 2}}'
    result = run_check(raw)
    assert result.ok
    assert result.answer == "x"


def test_key_text_inside_a_string_value_is_not_a_duplicate():
    answer = '"confidence": 1, "confidence": 2'
    raw = json.dumps({"answer": answer, "confidence": 0.9})
    result = run_check(raw)
    assert result.ok
    assert result.answer == answer


def test_reply_without_duplicates_is_unchanged():
    result = run_check(GOOD)
    assert result.status == booth.ACCEPTED
    assert result.answer == "x"
    assert result.confidence == 0.9


def test_parsed_stays_a_plain_dict_and_serialises():
    result = run_check(GOOD)
    assert type(result.parsed) is dict
    json.dumps(result.to_dict())


def test_duplicate_reply_is_retried_with_the_parse_failure_prompt():
    prompts = []
    replies = iter([DUPLICATE_REPLIES[0], GOOD])

    def call(p):
        prompts.append(p)
        return next(replies)

    result = booth.check(call, "q", max_retries=1)
    assert result.status == booth.REPAIRED
    assert len(prompts) == 2
    assert "could not be parsed" in prompts[1]


def test_duplicate_reply_is_rejected_by_acheck_too():
    result = run_acheck(DUPLICATE_REPLIES[0])
    assert not result.ok
    assert "duplicate keys" in result.attempts[0].error


def test_rejected_last_object_falls_back_to_an_earlier_valid_object():
    # Deliberate for 0.6.2: an object with a repeated key is invalid, and
    # invalid objects are skipped (the v0.5.9 last-valid-object rule), so an
    # earlier valid object is used. Revisit for 0.7.0 if that is too lenient.
    raw = GOOD + "\n" + DUPLICATE_REPLIES[0]
    result = run_check(raw)
    assert result.ok
    assert result.confidence == 0.9
    assert result.attempts[0].pre_json_text == ""


def test_attempt_from_parsed_rejects_reported_duplicates():
    attempt, error = _attempt_from_parsed(
        {"answer": "x", "confidence": 0.9}, "raw", ("confidence",)
    )
    assert attempt is None
    assert "duplicate keys" in error


def test_attempt_from_parsed_without_duplicates_still_accepts():
    attempt, error = _attempt_from_parsed({"answer": "x", "confidence": 0.9}, "raw")
    assert error is None
    assert attempt.answer == "x"


def test_position_iterator_still_yields_pairs():
    assert list(_iter_top_level_objects_with_pos('xx {"a": 1} yy')) == [({"a": 1}, 3)]


def test_custom_parse_fn_is_not_affected():
    # parse_fn hands BOOTH a dict, so there is no raw JSON to inspect.
    result = booth.check(
        lambda p: "anything",
        "q",
        max_retries=0,
        parse_fn=lambda raw: {"answer": "x", "confidence": 0.9},
    )
    assert result.ok


# ---------------------------------------------------------------------------
# Non-finite numbers: 1e400, NaN and Infinity decode without raising
# ---------------------------------------------------------------------------

NON_FINITE_ANSWERS = [
    '{"answer": 1e400, "confidence": 0.9}',
    '{"answer": -1e400, "confidence": 0.9}',
    '{"answer": NaN, "confidence": 0.9}',
    '{"answer": Infinity, "confidence": 0.9}',
    '{"answer": -Infinity, "confidence": 0.9}',
]


@pytest.mark.parametrize("raw", NON_FINITE_ANSWERS)
def test_non_finite_answer_is_rejected(raw):
    result = run_check(raw)
    assert not result.ok
    assert result.method == "parse_failure"
    assert "non-finite" in result.attempts[0].error


def test_the_strings_inf_and_nan_are_still_valid_answers():
    for text in ("inf", "nan"):
        result = run_check(json.dumps({"answer": text, "confidence": 0.9}))
        assert result.ok
        assert result.answer == text


@pytest.mark.parametrize("value, expected", [(3.5, "3.5"), (42, "42"), (True, "True")])
def test_finite_scalar_answers_are_still_stringified(value, expected):
    result = run_check(json.dumps({"answer": value, "confidence": 0.9}))
    assert result.ok
    assert result.answer == expected


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e400", "-1e400"])
def test_non_finite_confidence_is_rejected(literal):
    result = run_check('{"answer": "x", "confidence": %s}' % literal)
    assert not result.ok
    assert "out of the" in result.attempts[0].error


def test_huge_integer_confidence_is_rejected_as_too_large():
    result = run_check('{"answer": "x", "confidence": 1%s}' % ("0" * 400))
    assert not result.ok
    assert "too large" in result.attempts[0].error


# ---------------------------------------------------------------------------
# Async validator: rejected before any model call
# ---------------------------------------------------------------------------

async def _async_validator(answer):
    return True


class _AsyncCallableValidator:
    async def __call__(self, answer):
        return True


def _counting_call():
    calls = []

    def call(prompt):
        calls.append(prompt)
        return GOOD

    return call, calls


@pytest.mark.parametrize(
    "validator",
    [
        _async_validator,
        functools.partial(_async_validator),
        _AsyncCallableValidator(),
    ],
)
def test_async_validator_is_rejected_before_any_call(validator):
    call, calls = _counting_call()
    with pytest.raises(TypeError, match="validator must be synchronous"):
        booth.check(call, "q", validator=validator)
    assert calls == []


def test_async_validator_is_rejected_by_acheck_before_any_call():
    calls = []

    async def call(prompt):
        calls.append(prompt)
        return GOOD

    with pytest.raises(TypeError, match="validator must be synchronous"):
        asyncio.run(booth.acheck(call, "q", validator=_async_validator))
    assert calls == []


def test_non_callable_validator_still_reports_not_callable():
    call, calls = _counting_call()
    with pytest.raises(TypeError, match="must be callable"):
        booth.check(call, "q", validator="not a function")
    assert calls == []


def test_sync_validator_still_works():
    result = run_check(GOOD, validator=lambda a: a == "x")
    assert result.status == booth.ACCEPTED


def test_sync_function_returning_a_coroutine_hits_the_runtime_guard():
    # A lambda wrapping an async def passes the upfront check, so the runtime
    # guard stays as the backstop. It must close the coroutine cleanly.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = run_check(GOOD, validator=lambda a: _async_validator(a))
    assert not result.ok
    assert result.method == "validation"
    assert "coroutine" in result.attempts[0].validation_error


# ---------------------------------------------------------------------------
# Boundary table: no wrong-but-convertible reply may unwrap
# ---------------------------------------------------------------------------

REJECTED_REPLIES = [
    # Wrong type that still converts
    '{"answer": "x", "confidence": true}',
    '{"answer": "x", "confidence": "abc"}',
    '{"answer": {"city": "Paris"}, "confidence": 0.9}',
    '{"answer": ["a"], "confidence": 0.9}',
    '{"answer": "x", "confidence": 0.9, "ambiguous": "maybe"}',
    # Out of range or non-finite
    '{"answer": "x", "confidence": 1.5}',
    '{"answer": "x", "confidence": -0.1}',
    '{"answer": "x", "confidence": NaN}',
    '{"answer": "x", "confidence": Infinity}',
    '{"answer": 1e400, "confidence": 0.9}',
    # Empty or missing
    '{"answer": "   ", "confidence": 0.9}',
    '{"answer": null, "confidence": 0.9}',
    '{"answer": "x", "confidence": null}',
    '{"answer": "x"}',
    '{"confidence": 0.9}',
    # Contradiction
    DUPLICATE_REPLIES[0],
    # Not a response at all
    "hello",
    "",
]


@pytest.mark.parametrize("retries", [0, 1])
@pytest.mark.parametrize("raw", REJECTED_REPLIES)
def test_rejected_reply_never_unwraps(raw, retries):
    result = run_check(raw, max_retries=retries)
    assert not result.ok
    assert result.status not in (booth.ACCEPTED, booth.REPAIRED)
    with pytest.raises(booth.BoothRejected):
        result.unwrap()
    assert result.unwrap_or("fallback") == "fallback"


@pytest.mark.parametrize("raw", REJECTED_REPLIES)
def test_rejected_reply_never_unwraps_with_acheck(raw):
    result = run_acheck(raw)
    assert not result.ok
    with pytest.raises(booth.BoothRejected):
        result.unwrap()


def test_boundary_table_replies_all_fail_at_the_parser():
    # Guards the table itself: each entry is rejected by the parser, not by a
    # low confidence that would hide a parsing gap.
    for raw in REJECTED_REPLIES:
        attempt = _parse_response(raw)
        assert not attempt.parse_ok, raw