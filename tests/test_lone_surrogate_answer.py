"""A lone surrogate in 'answer' decodes as JSON but cannot be encoded as UTF-8 (#88)."""

import asyncio

import booth

LONE = '{"answer":"\\ud800","confidence":0.9}'
GOOD = '{"answer":"Paris","confidence":0.9}'
MSG = "'answer' contains characters that cannot be encoded as UTF-8"


def test_lone_surrogate_is_rejected_by_default_parser():
    r = booth.check(lambda p: LONE, "q", max_retries=0)
    assert r.status == booth.UNCERTAIN
    assert r.attempts[0].parse_ok is False
    assert r.attempts[0].error == MSG


def test_lone_surrogate_is_rejected_with_parse_fn():
    import json

    r = booth.check(lambda p: LONE, "q", max_retries=0, parse_fn=json.loads)
    assert r.status == booth.UNCERTAIN
    assert r.attempts[0].parse_ok is False
    assert r.attempts[0].error == MSG


def test_escaped_pair_is_still_accepted():
    r = booth.check(lambda p: '{"answer":"\\ud83d\\ude00","confidence":0.9}', "q")
    assert r.status == booth.ACCEPTED
    assert r.answer == "\U0001F600"
    r.answer.encode("utf-8")


def test_non_english_text_and_emoji_are_still_accepted():
    raw = '{"answer":"باريس 巴黎 😀","confidence":0.9}'
    r = booth.check(lambda p: raw, "q")
    assert r.status == booth.ACCEPTED
    assert r.answer == "باريس 巴黎 😀"


def test_bad_first_reply_then_good_is_repaired():
    replies = iter([LONE, GOOD])
    r = booth.check(lambda p: next(replies), "q", max_retries=1)
    assert r.status == booth.REPAIRED
    assert r.answer == "Paris"


def test_acheck_rejects_lone_surrogate():
    async def call_fn(p):
        return LONE

    r = asyncio.run(booth.acheck(call_fn, "q", max_retries=0))
    assert r.status == booth.UNCERTAIN
    assert r.attempts[0].error == MSG
