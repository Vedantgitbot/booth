"""Regression for non-string call_fn returns whose repr() raises."""

import asyncio
import sys

import pytest

import booth


class _BrokenRepr:
    def __repr__(self):
        raise RuntimeError("diagnostic failed")


@pytest.fixture
def huge_int():
    if not hasattr(sys, "set_int_max_str_digits"):
        pytest.skip("Python does not have an integer string conversion limit")
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(4300)
    try:
        yield 10**5000
    finally:
        sys.set_int_max_str_digits(previous)


def _check(async_mode, call_fn, max_retries=0):
    if async_mode:
        async def async_call_fn(prompt):
            return call_fn(prompt)

        return asyncio.run(
            booth.acheck(async_call_fn, "q", max_retries=max_retries)
        )
    return booth.check(call_fn, "q", max_retries=max_retries)


def _assert_call_failure(result, value):
    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.parse_ok is False
    assert attempt.raw_text == "<unrepresentable value>"
    assert attempt.error == f"call_fn returned {type(value).__name__}, expected str"
    assert result.status == booth.UNCERTAIN
    assert result.call_failed is True
    assert result.method == "parse_failure"
    assert result.detail == attempt.error


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_broken_repr_return_is_call_failure(async_mode):
    value = _BrokenRepr()

    result = _check(async_mode, lambda prompt: value)

    _assert_call_failure(result, value)


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_huge_int_return_is_call_failure(async_mode, huge_int):
    result = _check(async_mode, lambda prompt: huge_int)

    _assert_call_failure(result, huge_int)


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_retry_recovers_after_unrepresentable_return(async_mode):
    calls = []

    def call_fn(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            return _BrokenRepr()
        return '{"answer": "recovered", "confidence": 0.9}'

    result = _check(async_mode, call_fn, max_retries=1)

    assert result.status == booth.REPAIRED
    assert result.answer == "recovered"
    assert len(calls) == 2
    assert result.attempts[0].call_failed is True
    assert result.attempts[0].raw_text == "<unrepresentable value>"
    assert result.attempts[1].parse_ok is True


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_ordinary_non_string_return_keeps_repr(async_mode):
    result = _check(async_mode, lambda prompt: None)

    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.raw_text == "None"
    assert attempt.error == "call_fn returned NoneType, expected str"
    assert result.status == booth.UNCERTAIN
