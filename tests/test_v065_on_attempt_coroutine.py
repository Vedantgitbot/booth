"""v0.6.5: reject coroutines returned by on_attempt callbacks.

A sync wrapper around an async on_attempt callback returns a coroutine
without running the callback body. BOOTH closes that coroutine and raises
a clear TypeError instead of leaking an unawaited-coroutine warning or
silently discarding the callback execution.
"""

import asyncio
import gc
import inspect
import warnings

import pytest

import booth

GOOD = '{"answer": "a", "confidence": 0.9}'


def _sync_call_fn(prompt):
    return GOOD


async def _async_call_fn(prompt):
    return GOOD


def _run_and_expect_type_error(fn):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(TypeError, match="on_attempt returned a coroutine"):
            fn()
        gc.collect()
    unawaited = [
        str(w.message)
        for w in caught
        if issubclass(w.category, RuntimeWarning)
        and "was never awaited" in str(w.message)
    ]
    return unawaited


@pytest.mark.parametrize("use_async", [False, True], ids=["check", "acheck"])
def test_sync_wrapper_returning_coroutine_raises_and_closes(use_async):
    async def inner(index, attempt):
        return "ran"

    created = []

    def wrapper(index, attempt):
        coro = inner(index, attempt)
        created.append(coro)
        return coro

    if use_async:

        def run():
            return asyncio.run(
                booth.acheck(
                    _async_call_fn, "q", max_retries=0, on_attempt=wrapper
                )
            )

    else:

        def run():
            return booth.check(
                _sync_call_fn, "q", max_retries=0, on_attempt=wrapper
            )

    unawaited = _run_and_expect_type_error(run)

    assert unawaited == []
    assert len(created) == 1
    assert inspect.getcoroutinestate(created[0]) == inspect.CORO_CLOSED


def test_acheck_async_callback_returning_coroutine_raises_and_closes():
    async def inner(index, attempt):
        return "ran"

    created = []

    async def wrapper(index, attempt):
        coro = inner(index, attempt)
        created.append(coro)
        return coro

    def run():
        return asyncio.run(
            booth.acheck(_async_call_fn, "q", max_retries=0, on_attempt=wrapper)
        )

    unawaited = _run_and_expect_type_error(run)

    assert unawaited == []
    assert len(created) == 1
    assert inspect.getcoroutinestate(created[0]) == inspect.CORO_CLOSED


@pytest.mark.parametrize(
    "mode", ["check-sync", "acheck-sync", "acheck-async"]
)
def test_on_attempt_callback_runs_once(mode):
    calls = []

    if mode == "check-sync":
        result = booth.check(
            _sync_call_fn,
            "q",
            max_retries=0,
            on_attempt=lambda index, attempt: calls.append(index),
        )
    elif mode == "acheck-sync":
        result = asyncio.run(
            booth.acheck(
                _async_call_fn,
                "q",
                max_retries=0,
                on_attempt=lambda index, attempt: calls.append(index),
            )
        )
    else:

        async def callback(index, attempt):
            calls.append(index)

        result = asyncio.run(
            booth.acheck(_async_call_fn, "q", max_retries=0, on_attempt=callback)
        )

    assert result.status == booth.ACCEPTED
    assert calls == [0]
