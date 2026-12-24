"""v0.6.5: close coroutines returned by call_fn.

A synchronous wrapper around an async function bypasses the upfront async
callable check and returns a coroutine at run time. BOOTH records that as a
failed attempt, but must close the coroutine so Python does not emit an
unawaited-coroutine RuntimeWarning when it is collected.
"""

import asyncio
import gc
import inspect
import warnings

import pytest

import booth

GOOD = '{"answer": "a", "confidence": 0.9}'


def _run_and_collect_unawaited_warnings(fn):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = fn()
        gc.collect()
    unawaited = [
        str(w.message)
        for w in caught
        if issubclass(w.category, RuntimeWarning)
        and "was never awaited" in str(w.message)
    ]
    return result, unawaited


@pytest.mark.parametrize("use_async", [False, True], ids=["check", "acheck"])
def test_call_fn_returning_coroutine_is_closed_and_fails_without_warning(use_async):
    async def inner(prompt):
        return GOOD

    created = []

    if use_async:

        async def wrapper(prompt):
            coro = inner(prompt)
            created.append(coro)
            return coro

        def run():
            return asyncio.run(booth.acheck(wrapper, "q", max_retries=0))

    else:

        def wrapper(prompt):
            coro = inner(prompt)
            created.append(coro)
            return coro

        def run():
            return booth.check(wrapper, "q", max_retries=0)

    result, unawaited = _run_and_collect_unawaited_warnings(run)

    assert unawaited == []
    assert len(created) == 1
    assert inspect.getcoroutinestate(created[0]) == inspect.CORO_CLOSED
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.call_failed is True
    assert result.detail == "call_fn returned coroutine, expected str"
    assert result.n_attempts == 1
    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.parse_ok is False
    assert attempt.error == "call_fn returned coroutine, expected str"
    assert attempt.raw_text.startswith("<coroutine object ")
    assert ".inner at 0x" in attempt.raw_text

