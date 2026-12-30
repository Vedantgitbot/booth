"""Regression tests for #119: a broken outer object must not expose its nested object."""

import asyncio

import booth

NESTED = '{"answer":"WRONG","confidence":0.99}'
GOOD = '{"answer":"right","confidence":0.9}'


def _check(raw):
    return booth.check(lambda prompt: raw, "q", max_retries=0)


def test_trailing_comma_outer_object_is_parse_failure():
    raw = '{"answer":"right","confidence":0.1,"source":' + NESTED + ",}"
    result = _check(raw)
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.answer != "WRONG"


def test_python_false_outer_object_is_parse_failure():
    raw = '{"answer":"right","confidence":0.1,"ambiguous":False,"source":' + NESTED + "}"
    result = _check(raw)
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.answer != "WRONG"


def test_truncated_outer_object_is_parse_failure():
    raw = '{"answer":"right","confidence":0.1,"source":' + NESTED
    result = _check(raw)
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.answer != "WRONG"


def test_braces_before_the_answer_are_still_accepted():
    for prefix in ("{{...}} ", "[{...}] ", '{5" pipe} '):
        result = _check(prefix + GOOD)
        assert result.status == booth.ACCEPTED, prefix
        assert result.answer == "right"


def test_braces_inside_strings_are_still_accepted():
    raw = '{"answer":"a } and a { in text","confidence":0.9}'
    result = _check(raw)
    assert result.status == booth.ACCEPTED
    assert result.answer == "a } and a { in text"
    # A broken object whose string holds braces is skipped whole, then the
    # following valid object is used.
    broken = '{"note":"} { \\" }","x":!} '
    result = _check(broken + GOOD)
    assert result.status == booth.ACCEPTED
    assert result.answer == "right"


def test_earlier_complete_object_used_when_later_one_is_truncated():
    raw = GOOD + ' {"answer":"late","confidence":0.9,"source":' + NESTED
    result = _check(raw)
    assert result.status == booth.ACCEPTED
    assert result.answer == "right"


def test_acheck_also_rejects_nested_object_of_broken_outer():
    raw = '{"answer":"right","confidence":0.1,"source":' + NESTED + ",}"

    async def call_fn(prompt):
        return raw

    result = asyncio.run(booth.acheck(call_fn, "q", max_retries=0))
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.answer != "WRONG"
