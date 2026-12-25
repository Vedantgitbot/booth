"""Regression tests for custom parser interpretation conversion (#99)."""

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


class _RecursiveList(list):
    def __repr__(self):
        return repr(self[0])


def _deep_list():
    value = []
    for _ in range(sys.getrecursionlimit() + 100):
        value = [value]
    try:
        str(value)
    except RecursionError:
        return value

    # Some Python versions allow a deeper built-in list repr than the
    # Python recursion limit. A nested list subclass exercises the same
    # conversion failure with Python-level recursion on those versions.
    value = 0
    for _ in range(sys.getrecursionlimit() + 100):
        value = _RecursiveList([value])
    return value


class _OverflowingString:
    def __str__(self):
        raise OverflowError("custom conversion overflow")


def _check(async_mode, parse_fn, max_retries):
    if async_mode:
        async def call_fn(prompt):
            return "r"

        return asyncio.run(booth.acheck(call_fn, "q", parse_fn=parse_fn,
                                        max_retries=max_retries))
    return booth.check(lambda prompt: "r", "q", parse_fn=parse_fn,
                       max_retries=max_retries)


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize("field", ["interpretations", "chosen_interpretation"])
@pytest.mark.parametrize("kind", ["huge_int", "deep_list", "overflow"])
@pytest.mark.parametrize("retry", [False, True], ids=["exhausted", "retry"])
def test_unstringifiable_interpretation_is_parse_failure(
    async_mode, field, kind, retry, request
):
    if kind == "huge_int":
        value = request.getfixturevalue("huge_int")
    elif kind == "deep_list":
        value = _deep_list()
    else:
        value = _OverflowingString()
    if field == "interpretations":
        value = ["valid first element", value]

    calls = []

    def parse_fn(raw):
        calls.append(raw)
        if retry and len(calls) == 2:
            return {"answer": "recovered", "confidence": 0.9}
        return {"answer": "x", "confidence": 0.9, field: value}

    result = _check(async_mode, parse_fn, int(retry))
    attempt = result.attempts[0]
    suffix = "strings" if field == "interpretations" else "a string"
    assert attempt.error == f"'{field}' could not be converted to {suffix}"
    assert attempt.parse_ok is False
    assert attempt.call_failed is False
    assert attempt.parsed is None
    if retry:
        assert result.status == booth.REPAIRED
        assert result.answer == "recovered"
        assert result.n_attempts == 2
        assert result.attempts[1].parse_ok is True
    else:
        assert result.status == booth.UNCERTAIN
        assert result.all_parse_failed is True
        assert result.n_attempts == 1
        assert result.detail == attempt.error
    assert calls == ["r"] * (2 if retry else 1)


@pytest.mark.parametrize("async_mode", [False, True], ids=["check", "acheck"])
def test_valid_interpretation_values_keep_existing_conversion(async_mode):
    parsed = {
        "answer": "x", "confidence": 0.9, "ambiguous": True,
        "interpretations": [0, "option", False], "chosen_interpretation": 0,
    }
    result = _check(async_mode, lambda raw: parsed, 0)
    assert result.status == booth.AMBIGUOUS
    assert result.attempts[0].parse_ok is True
    assert result.attempts[0].interpretations == ["0", "option", "False"]
    assert result.attempts[0].chosen_interpretation == "0"
    assert result.attempts[0].parsed == parsed
