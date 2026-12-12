"""v0.7.0: max_response_chars= on check() and acheck().

A reply longer than the cap is a normal parse failure, not an exception. The
cap runs before either parser, and the stored raw_text is truncated so the
guard also bounds the memory kept on the result.
"""
import asyncio
import inspect
import json

import pytest

import booth
from booth.core import DEFAULT_MAX_RESPONSE_CHARS


def reply(answer="4", confidence=0.9):
    return json.dumps({
        "ambiguous": False,
        "interpretations": [],
        "chosen_interpretation": None,
        "answer": answer,
        "confidence": confidence,
    })


def parse_failure(result):
    assert result.status == booth.UNCERTAIN
    assert result.ok is False
    assert result.method == "parse_failure"
    attempt = result.attempts[0]
    assert attempt.parse_ok is False
    assert attempt.call_failed is False
    assert attempt.answer is None
    assert attempt.parsed is None
    return attempt


# --- boundary -------------------------------------------------------------

def test_reply_exactly_at_the_limit_is_parsed():
    raw = reply("4")
    result = booth.check(
        lambda prompt: raw, "q", max_retries=0, max_response_chars=len(raw)
    )
    assert result.status == booth.ACCEPTED
    assert result.attempts[0].raw_text == raw


def test_reply_one_character_over_the_limit_is_a_parse_failure():
    raw = reply("4")
    limit = len(raw) - 1
    result = booth.check(
        lambda prompt: raw, "q", max_retries=0, max_response_chars=limit
    )
    attempt = parse_failure(result)
    assert attempt.error == (
        f"response exceeded max_response_chars ({limit}): "
        f"got {len(raw)} characters"
    )


def test_default_cap_is_256_kib_and_is_the_boundary():
    assert DEFAULT_MAX_RESPONSE_CHARS == 262_144
    assert booth.DEFAULT_MAX_RESPONSE_CHARS == DEFAULT_MAX_RESPONSE_CHARS

    # Build valid replies whose total length is exactly the cap, and one over.
    pad = DEFAULT_MAX_RESPONSE_CHARS - len(reply(""))
    at_limit = reply("x" * pad)
    over_limit = reply("x" * (pad + 1))
    assert len(at_limit) == DEFAULT_MAX_RESPONSE_CHARS
    assert len(over_limit) == DEFAULT_MAX_RESPONSE_CHARS + 1

    accepted = booth.check(lambda prompt: at_limit, "q", max_retries=0)
    assert accepted.status == booth.ACCEPTED

    rejected = booth.check(lambda prompt: over_limit, "q", max_retries=0)
    attempt = parse_failure(rejected)
    assert "max_response_chars" in attempt.error


def test_none_disables_the_default_cap():
    # Over DEFAULT_MAX_RESPONSE_CHARS, so this only passes if None disables it.
    raw = reply("x" * (DEFAULT_MAX_RESPONSE_CHARS + 10))
    result = booth.check(
        lambda prompt: raw, "q", max_retries=0, max_response_chars=None
    )
    assert result.status == booth.ACCEPTED
    assert result.attempts[0].raw_text == raw


def test_cap_is_checked_before_the_nesting_guard():
    # 300,000 characters of deeply nested JSON. Both guards would reject it;
    # the size cap runs first, so that is the error the caller sees.
    raw = '{"a":' * 50000 + '1' + '}' * 50000
    result = booth.check(lambda prompt: raw, "q", max_retries=0)
    attempt = parse_failure(result)
    assert "max_response_chars" in attempt.error
    assert "nesting" not in attempt.error


# --- stored reply ---------------------------------------------------------

def test_oversized_reply_is_truncated_in_the_attempt_and_to_dict():
    raw = reply("x" * 500)
    limit = 40
    result = booth.check(
        lambda prompt: raw, "q", max_retries=0, max_response_chars=limit
    )
    attempt = parse_failure(result)

    assert attempt.raw_text.startswith(raw[:limit])
    assert "truncated" in attempt.raw_text
    assert str(len(raw)) in attempt.raw_text
    assert len(attempt.raw_text) < len(raw)

    # to_dict() must expose the same bounded text, not the full reply.
    payload = result.to_dict()
    assert payload["attempts"][0]["raw_text"] == attempt.raw_text


def test_truncation_never_makes_raw_text_longer_than_the_reply():
    # One character over the limit: the full reply is shorter than the
    # truncation marker would be, so it is kept as-is.
    raw = reply("4")
    result = booth.check(
        lambda prompt: raw, "q", max_retries=0, max_response_chars=len(raw) - 1
    )
    attempt = parse_failure(result)
    assert attempt.raw_text == raw
    assert "truncated" not in attempt.raw_text


# --- parser ordering and retries ------------------------------------------

def test_custom_parse_fn_is_not_called_for_an_oversized_reply():
    def parse_fn(raw):
        raise AssertionError("parse_fn must not run over the size cap")

    result = booth.check(
        lambda prompt: "x" * 100,
        "q",
        max_retries=0,
        parse_fn=parse_fn,
        max_response_chars=10,
    )
    attempt = parse_failure(result)
    assert "max_response_chars" in attempt.error


def test_retry_after_an_oversized_reply_does_not_repeat_the_whole_reply():
    oversized = reply("x" * 500)
    good = reply("4")
    prompts = []

    def call_fn(prompt):
        prompts.append(prompt)
        return oversized if len(prompts) == 1 else good

    result = booth.check(
        call_fn, "q", max_retries=1, max_response_chars=200
    )
    assert result.status == booth.REPAIRED
    assert len(result.attempts) == 2
    assert result.attempts[1].parse_ok is True
    assert "x" * 400 not in prompts[1]
    assert "could not be parsed" in prompts[1]


def test_non_string_return_is_still_a_call_failure():
    result = booth.check(
        lambda prompt: {"answer": "4"}, "q", max_retries=0, max_response_chars=1
    )
    attempt = result.attempts[0]
    assert attempt.call_failed is True
    assert attempt.parse_ok is False
    assert "expected str" in attempt.error
    assert "max_response_chars" not in attempt.error


# --- argument validation --------------------------------------------------

@pytest.mark.parametrize(
    "value, expected",
    [
        (0, ValueError),
        (-1, ValueError),
        (True, TypeError),
        (False, TypeError),
        (1.5, TypeError),
        ("100", TypeError),
    ],
)
def test_invalid_max_response_chars_is_rejected_before_any_call(value, expected):
    calls = []

    def call_fn(prompt):
        calls.append(prompt)
        return reply()

    with pytest.raises(expected):
        booth.check(call_fn, "q", max_response_chars=value)
    assert calls == []


def test_invalid_max_response_chars_is_rejected_before_an_async_call():
    calls = []

    async def call_fn(prompt):
        calls.append(prompt)
        return reply()

    with pytest.raises(ValueError):
        asyncio.run(booth.acheck(call_fn, "q", max_response_chars=0))
    assert calls == []


# --- async parity ---------------------------------------------------------

def test_acheck_applies_the_same_cap():
    raw = reply("4")

    async def call_fn(prompt):
        return raw

    result = asyncio.run(
        booth.acheck(
            call_fn, "q", max_retries=0, max_response_chars=len(raw) - 1
        )
    )
    attempt = parse_failure(result)
    assert "max_response_chars" in attempt.error
    assert str(len(raw)) in attempt.error


def test_acheck_uses_the_default_cap_when_the_argument_is_omitted():
    raw = reply("x" * DEFAULT_MAX_RESPONSE_CHARS)
    assert len(raw) > DEFAULT_MAX_RESPONSE_CHARS

    async def call_fn(prompt):
        return raw

    result = asyncio.run(booth.acheck(call_fn, "q", max_retries=0))
    attempt = parse_failure(result)
    assert "max_response_chars" in attempt.error
    assert str(DEFAULT_MAX_RESPONSE_CHARS) in attempt.error


def test_acheck_accepts_a_reply_at_the_limit():
    raw = reply("4")

    async def call_fn(prompt):
        return raw

    result = asyncio.run(
        booth.acheck(
            call_fn, "q", max_retries=0, max_response_chars=len(raw)
        )
    )
    assert result.status == booth.ACCEPTED


# --- public surface -------------------------------------------------------

def test_default_constant_is_public():
    assert "DEFAULT_MAX_RESPONSE_CHARS" in booth.__all__
    assert booth.DEFAULT_MAX_RESPONSE_CHARS == DEFAULT_MAX_RESPONSE_CHARS


def test_max_response_chars_is_keyword_only_on_both_entry_points():
    for func in (booth.check, booth.acheck):
        parameter = inspect.signature(func).parameters["max_response_chars"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default == DEFAULT_MAX_RESPONSE_CHARS
