"""Custom parsers can return NumPy scalars that JSON decoding never produces."""

import asyncio

import pytest

import booth

np = pytest.importorskip("numpy")


@pytest.mark.parametrize("value", [True, False])
def test_numpy_boolean_confidence_is_a_parse_failure(value):
    result = booth.check(
        lambda prompt: "raw",
        "q",
        parse_fn=lambda raw: {"answer": "x", "confidence": np.bool_(value)},
        max_retries=0,
    )

    assert result.status == booth.UNCERTAIN
    assert result.all_parse_failed
    assert result.confidence is None
    assert result.attempts[0].error == "'confidence' was a boolean, not a number"


def test_acheck_retries_numpy_boolean_and_accepts_numpy_float():
    async def call_fn(prompt):
        return "raw"

    scores = iter([np.bool_(True), np.float32(0.875)])
    result = asyncio.run(booth.acheck(
        call_fn,
        "q",
        parse_fn=lambda raw: {"answer": "x", "confidence": next(scores)},
        max_retries=1,
    ))

    assert result.status == booth.REPAIRED
    assert result.attempts[0].parse_ok is False
    assert result.confidence == 0.875
