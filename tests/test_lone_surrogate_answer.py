import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import booth

BAD = '{"answer":"\\ud800","confidence":0.9}'
GOOD = '{"answer":"ok","confidence":0.9}'


def test_lone_surrogate_rejected_default_parser():
    r = booth.check(lambda p: BAD, "q")
    assert r.status == booth.UNCERTAIN
    assert r.attempts[-1].parse_ok is False
    assert "cannot be encoded as UTF-8" in r.attempts[-1].error


def test_lone_surrogate_rejected_parse_fn():
    r = booth.check(
        lambda p: "ignored",
        "q",
        parse_fn=lambda raw: {"answer": "\ud800", "confidence": 0.9},
    )
    assert r.status == booth.UNCERTAIN
    assert r.attempts[-1].parse_ok is False


def test_valid_surrogate_pair_and_unicode_accepted():
    r = booth.check(lambda p: '{"answer":"\\ud83d\\ude00 café","confidence":0.9}', "q")
    assert r.status == booth.ACCEPTED
    assert r.answer == "\U0001f600 café"


def test_bad_then_good_is_repaired():
    replies = iter([BAD, GOOD])
    r = booth.check(lambda p: next(replies), "q")
    assert r.status == booth.REPAIRED
    assert r.answer == "ok"


def test_acheck_rejects_lone_surrogate():
    async def call_fn(prompt):
        return BAD

    r = asyncio.run(booth.acheck(call_fn, "q"))
    assert r.status == booth.UNCERTAIN
    assert r.attempts[-1].parse_ok is False
