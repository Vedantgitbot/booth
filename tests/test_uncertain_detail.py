"""UNCERTAIN results from check()/acheck() expose why in detail (#82)."""

import asyncio

import booth


def test_parse_failure_detail_is_the_last_attempt_error():
    result = booth.check(lambda prompt: "not json", "q", max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.reason is None
    assert result.detail == result.attempts[-1].error
    assert result.detail


def test_call_failure_detail_is_the_call_error():
    def boom(prompt):
        raise RuntimeError("provider down")

    result = booth.check(boom, "q", max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.detail == "provider down"


def test_low_confidence_detail_names_confidence_and_threshold():
    raw = '{"answer": "x", "confidence": 0.2}'
    result = booth.check(lambda prompt: raw, "q", threshold=0.7, max_retries=0)

    assert result.status == booth.UNCERTAIN
    assert result.attempts[-1].error is None
    assert result.detail == "confidence 0.2 below threshold 0.7"


def test_validation_failure_detail_is_the_validation_error():
    raw = '{"answer": "x", "confidence": 0.9}'
    result = booth.check(
        lambda prompt: raw,
        "q",
        max_retries=0,
        validator=lambda answer: (False, "no digits"),
    )

    assert result.status == booth.UNCERTAIN
    assert result.detail == "no digits"


def test_detail_describes_the_final_attempt_not_an_earlier_one():
    replies = iter(['{"answer": "x", "confidence": 0.2}', "not json"])
    result = booth.check(lambda prompt: next(replies), "q", max_retries=1)

    assert result.status == booth.UNCERTAIN
    assert result.detail == result.attempts[-1].error


def test_acheck_uncertain_detail_is_populated():
    async def call(prompt):
        return "not json"

    result = asyncio.run(booth.acheck(call, "q", max_retries=0))

    assert result.status == booth.UNCERTAIN
    assert result.detail == result.attempts[-1].error


def test_accepted_result_detail_stays_none():
    raw = '{"answer": "x", "confidence": 0.9}'
    result = booth.check(lambda prompt: raw, "q", max_retries=0)

    assert result.status == booth.ACCEPTED
    assert result.detail is None
    assert result.reason is None
