"""AI-assisted regression for validation diagnosis after an unparseable retry."""

import asyncio

import pytest

import booth


REJECTED_REPLY = '{"answer":"not-an-order-id","confidence":0.9}'


@pytest.mark.parametrize("use_async", [False, True], ids=["check", "acheck"])
@pytest.mark.parametrize(
    "tail",
    [REJECTED_REPLY, "No JSON in this reply."],
    ids=["repeated-json-control", "unparseable-retry"],
)
def test_method_retains_validation_rejection(tail: str, use_async: bool) -> None:
    replies = iter([REJECTED_REPLY, tail])

    def call_fn(prompt: str) -> str:
        return next(replies)

    async def async_call_fn(prompt: str) -> str:
        return next(replies)

    if use_async:
        result = asyncio.run(booth.acheck(
            async_call_fn, "Give the numeric order ID.",
            threshold=0.7, max_retries=1, validator=str.isdigit,
        ))
    else:
        result = booth.check(
            call_fn, "Give the numeric order ID.",
            threshold=0.7, max_retries=1, validator=str.isdigit,
        )

    assert result.n_attempts == 2
    assert [attempt.raw_text for attempt in result.attempts] == [REJECTED_REPLY, tail]
    assert result.attempts[0].parse_ok is True
    assert result.attempts[0].passed_validation is False
    assert result.attempts[1].parse_ok == (tail == REJECTED_REPLY)
    assert all(
        attempt.confidence == 0.9 and not attempt.passed_validation
        for attempt in result.attempts if attempt.parse_ok
    )
    assert result.status == booth.UNCERTAIN
    assert result.answer == "not-an-order-id"
    assert result.confidence == 0.9
    assert result.all_parse_failed is False
    assert result.method == "validation"
