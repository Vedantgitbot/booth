"""threshold= rejects booleans and non-numbers before any model call."""

import asyncio

import pytest

import booth


def test_threshold_bool_raises_typeerror_before_calling_model():
    calls = []

    def call_fn(prompt):
        calls.append(prompt)
        return '{"answer": "Paris", "confidence": 0.9}'

    with pytest.raises(TypeError, match="threshold must be a real number, got bool"):
        booth.check(call_fn, "Capital of France?", threshold=True)

    assert calls == []


def test_threshold_false_raises_typeerror():
    with pytest.raises(TypeError, match="threshold must be a real number, got bool"):
        booth.check(lambda prompt: '{"answer": "Paris", "confidence": 0.9}', "q", threshold=False)


@pytest.mark.parametrize("bad", ["0.7", None, [0.7]])
def test_threshold_non_number_raises_typeerror(bad):
    with pytest.raises(TypeError, match="threshold must be a real number"):
        booth.check(lambda prompt: '{"answer": "Paris", "confidence": 0.9}', "q", threshold=bad)


def test_async_threshold_bool_raises_typeerror():
    calls = []

    async def call_fn(prompt):
        calls.append(prompt)
        return '{"answer": "Paris", "confidence": 0.9}'

    async def go():
        return await booth.acheck(call_fn, "q", threshold=True)

    with pytest.raises(TypeError, match="threshold must be a real number, got bool"):
        asyncio.run(go())

    assert calls == []


def test_threshold_int_is_still_accepted():
    result = booth.check(
        lambda prompt: '{"answer": "Paris", "confidence": 0.9}',
        "q",
        threshold=0,
    )
    assert result.status == booth.ACCEPTED
