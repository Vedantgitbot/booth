"""Regression for callback failures whose own str() or repr() raises.

An exception from a callback, or an unusable compare_fn result, must become the
documented failure even when it cannot be formatted for the diagnostic.
"""

import asyncio

import pytest

import booth

PLACEHOLDER = "<unrepresentable value>"
GOOD = '{"answer": "Paris", "confidence": 0.9}'


class BrokenStr(Exception):
    def __str__(self):
        raise RuntimeError("broken str")


class BrokenRepr:
    def __repr__(self):
        raise RuntimeError("broken repr")


def raising(error):
    def callback(*_args):
        raise error
    return callback


def run(entry, call_fn, **kwargs):
    if entry == "check":
        return booth.check(call_fn, "q", **kwargs)

    async def async_call_fn(prompt):
        return call_fn(prompt)

    return asyncio.run(booth.acheck(async_call_fn, "q", **kwargs))


both_entry_points = pytest.mark.parametrize("entry", ["check", "acheck"])


@pytest.mark.parametrize("value", [BrokenRepr(), [BrokenRepr()]], ids=["object", "in-a-list"])
def test_unusable_comparator_result_is_invalid_score(value):
    result = booth.check_with_evidence(
        "a", ["b"], lambda a, e: value, comparator="synthetic", evidence_ids=["d1"],
    )
    assert result.status == booth.UNCERTAIN
    assert result.reason == booth.INVALID_SCORE
    assert result.detail == f"compare_fn returned a non-numeric value: {PLACEHOLDER}"
    assert result.checker_failed is True
    assert result.confidence is None
    assert result.evidence_threshold is None
    assert result.comparator == "synthetic"
    assert result.evidence_ids == ["d1"]
    assert result.evidence_count == 1


def test_comparator_exception_is_compare_failed():
    result = booth.check_with_evidence("a", ["b"], raising(BrokenStr()))
    assert result.status == booth.UNCERTAIN
    assert result.reason == booth.COMPARE_FAILED
    assert result.detail == f"BrokenStr: {PLACEHOLDER}"
    assert result.checker_failed is True


@both_entry_points
def test_call_fn_exception_is_a_failed_attempt(entry):
    result = run(entry, raising(BrokenStr()), max_retries=1)
    assert result.status == booth.UNCERTAIN
    assert result.call_failed is True
    assert result.n_attempts == 2
    assert result.attempts[0].error == PLACEHOLDER
    assert result.attempts[0].raw_text == f"BrokenStr: {PLACEHOLDER}"


@both_entry_points
def test_call_fn_exception_can_be_retried(entry):
    replies = iter([BrokenStr(), GOOD])

    def call_fn(_prompt):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    result = run(entry, call_fn, max_retries=1)
    assert result.status == booth.REPAIRED
    assert result.answer == "Paris"


@both_entry_points
def test_validator_exception_is_a_validation_failure(entry):
    result = run(entry, lambda p: GOOD, validator=raising(BrokenStr()), max_retries=0)
    assert result.status == booth.UNCERTAIN
    assert result.method == "validation"
    assert result.detail == f"Validator raised BrokenStr: {PLACEHOLDER}"


@both_entry_points
def test_parse_fn_exception_is_a_parse_failure(entry):
    result = run(entry, lambda p: GOOD, parse_fn=raising(BrokenStr()), max_retries=0)
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.detail == f"parse_fn raised BrokenStr: {PLACEHOLDER}"


def test_ordinary_diagnostics_are_unchanged():
    error = ValueError("no")
    compared = booth.check_with_evidence("a", ["b"], raising(error))
    assert compared.detail == "ValueError: no"
    scored = booth.check_with_evidence("a", ["b"], lambda a, e: "x")
    assert scored.detail == "compare_fn returned a non-numeric value: 'x'"
    called = booth.check(raising(error), "q", max_retries=0).attempts[0]
    assert (called.raw_text, called.error) == ("ValueError: no", "no")
    validated = booth.check(lambda p: GOOD, "q", validator=raising(error), max_retries=0)
    assert validated.detail == "Validator raised ValueError: no"
    parsed = booth.check(lambda p: GOOD, "q", parse_fn=raising(error), max_retries=0)
    assert parsed.detail == "parse_fn raised ValueError: no"
