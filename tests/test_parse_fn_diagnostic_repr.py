"""Regression for malformed parse_fn values whose repr() raises (#102)."""

import asyncio
import sys

import pytest

import booth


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


def _check(async_mode, parse_fn, max_retries):
    if async_mode:
        async def call_fn(prompt):
            return "r"

        return asyncio.run(booth.acheck(call_fn, "q", parse_fn=parse_fn,
                                        max_retries=max_retries))
    return booth.check(lambda prompt: "r", "q", parse_fn=parse_fn,
                       max_retries=max_retries)


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize("field", ["ambiguous", "confidence"])
@pytest.mark.parametrize("retry", [False, True], ids=["exhausted", "retry"])
def test_huge_invalid_value_is_parse_failure(async_mode, field, retry, huge_int):
    value = huge_int if field == "ambiguous" else [huge_int]
    calls = []

    def parse_fn(raw):
        calls.append(raw)
        if retry and len(calls) == 2:
            return {"answer": "recovered", "confidence": 0.9}
        return {"answer": "x", "confidence": 0.9, field: value}

    result = _check(async_mode, parse_fn, int(retry))
    attempt = result.attempts[0]
    expected = ("'ambiguous' had an unrecognized value" if field == "ambiguous"
                else "'confidence' could not be converted to a float")
    assert attempt.error.startswith(expected)
    assert "unrepresentable" in attempt.error
    assert attempt.parse_ok is False
    assert attempt.call_failed is False
    assert attempt.parsed is None
    assert calls == ["r"] * (2 if retry else 1)
    if retry:
        assert result.status == booth.REPAIRED
        assert result.answer == "recovered"
        assert result.attempts[1].parse_ok is True
    else:
        assert result.status == booth.UNCERTAIN
        assert result.all_parse_failed is True
        assert result.detail == attempt.error


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize("field,error", [
    ("ambiguous", "'ambiguous' had an unrecognized value: 'maybe'"),
    ("confidence", "'confidence' could not be converted to a float: 'maybe'"),
])
def test_ordinary_invalid_value_keeps_diagnostic(async_mode, field, error):
    result = _check(async_mode, lambda raw: {
        "answer": "x", "confidence": 0.9, field: "maybe",
    }, 0)
    assert result.status == booth.UNCERTAIN
    assert result.attempts[0].error == error


class _BrokenRepr:
    def __repr__(self):
        raise RuntimeError("diagnostic failed")


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize("field", ["ambiguous", "confidence"])
def test_custom_repr_failure_is_parse_failure(async_mode, field):
    result = _check(async_mode, lambda raw: {
        "answer": "x", "confidence": 0.9, field: _BrokenRepr(),
    }, 0)
    assert result.status == booth.UNCERTAIN
    assert result.all_parse_failed is True
    assert result.attempts[0].parse_ok is False
    assert result.attempts[0].error.endswith("<unrepresentable value>")
    assert field in result.attempts[0].error
