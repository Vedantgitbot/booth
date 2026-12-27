"""Regression for call_fn exceptions whose message cannot be formatted."""

import asyncio
import sys

import pytest

import booth


class _BrokenMessage(Exception):
    def __str__(self):
        raise RuntimeError("message failed")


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


def _raise(error):
    def call_fn(prompt):
        raise error

    return call_fn


def _assert_call_failure(result, exception_type):
    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.parse_ok is False
    assert attempt.error == "<unrepresentable value>"
    assert attempt.raw_text == f"{exception_type}: <unrepresentable value>"
    assert result.status == booth.UNCERTAIN
    assert result.call_failed is True
    assert result.method == "parse_failure"
    assert result.detail == "<unrepresentable value>"


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_broken_exception_message_is_call_failure(async_mode):
    error = _BrokenMessage("detail")

    result = _check(async_mode, _raise(error))

    _assert_call_failure(result, "_BrokenMessage")


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_huge_integer_exception_message_is_call_failure(async_mode, huge_int):
    result = _check(async_mode, _raise(ValueError(huge_int)))

    _assert_call_failure(result, "ValueError")


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_retry_recovers_after_unrepresentable_exception_message(async_mode):
    calls = []

    def call_fn(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            raise _BrokenMessage("detail")
        return '{"answer": "recovered", "confidence": 0.9}'

    result = _check(async_mode, call_fn, max_retries=1)

    assert result.status == booth.REPAIRED
    assert result.answer == "recovered"
    assert len(calls) == 2
    assert result.attempts[0].call_failed is True
    assert result.attempts[0].raw_text == "_BrokenMessage: <unrepresentable value>"
    assert result.attempts[1].parse_ok is True


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize(
    ("error", "message"),
    [(RuntimeError("timeout"), "timeout"), (RuntimeError(), "")],
    ids=["ordinary", "empty"],
)
def test_ordinary_exception_messages_are_unchanged(async_mode, error, message):
    result = _check(async_mode, _raise(error))

    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.error == message
    assert attempt.raw_text == f"RuntimeError: {message}"
    assert result.status == booth.UNCERTAIN
    assert result.detail == (message or f"RuntimeError: {message}")
