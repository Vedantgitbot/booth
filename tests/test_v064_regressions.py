"""v0.6.4: UNCERTAIN results explain themselves in detail, and non-collection
evidence fails loudly. Each test pins an input and the exact result."""

import asyncio

import pytest

import booth

GOOD = '{"answer": "a", "confidence": %s}'


def _call_raising(message):
    def call(prompt):
        raise TimeoutError(message)

    return call


def _replies(*texts):
    it = iter(texts)
    return lambda prompt: next(it)


# --- detail on check()/acheck() results that end UNCERTAIN (#82, #83) ---


def test_detail_is_the_call_error_message():
    r = booth.check(_call_raising("slow"), "q", max_retries=0)
    assert r.status == booth.UNCERTAIN
    assert r.detail == "slow"


def test_detail_names_the_exception_type_when_its_message_is_empty():
    r = booth.check(_call_raising(""), "q", max_retries=0)
    assert r.detail == "TimeoutError: "


def test_detail_is_the_parse_error_for_a_garbage_reply():
    r = booth.check(lambda p: "nope", "q", max_retries=0)
    assert r.detail == "no candidate contained a valid JSON object"


def test_detail_states_confidence_and_threshold():
    r = booth.check(lambda p: GOOD % "0.3", "q", max_retries=0)
    assert r.detail == "confidence 0.3 below threshold 0.7"
    r = booth.check(lambda p: GOOD % "0.3", "q", threshold=0.5, max_retries=0)
    assert r.detail == "confidence 0.3 below threshold 0.5"


def test_detail_is_the_validator_message():
    r = booth.check(
        lambda p: GOOD % "0.9", "q", max_retries=0,
        validator=lambda a: (False, "bad format"),
    )
    assert r.detail == "bad format"
    r = booth.check(
        lambda p: GOOD % "0.9", "q", max_retries=0, validator=lambda a: False
    )
    assert r.detail == "Validator returned False"


def test_detail_describes_the_final_attempt_only():
    r = booth.check(_replies("nope", GOOD % "0.3"), "q", max_retries=1)
    assert r.detail == "confidence 0.3 below threshold 0.7"
    r = booth.check(_replies(GOOD % "0.3", "nope"), "q", max_retries=1)
    assert r.detail == "no candidate contained a valid JSON object"


def test_acheck_fills_detail_too():
    async def call(prompt):
        return GOOD % "0.2"

    r = asyncio.run(booth.acheck(call, "q", max_retries=0))
    assert r.detail == "confidence 0.2 below threshold 0.7"
    r = asyncio.run(booth.acheck(call, "q", threshold=0.5, max_retries=0))
    assert r.detail == "confidence 0.2 below threshold 0.5"


def test_accepted_and_ambiguous_results_have_no_detail():
    assert booth.check(lambda p: GOOD % "0.9", "q", max_retries=0).detail is None
    amb = '{"ambiguous": true, "answer": "a", "confidence": 0.9}'
    assert booth.check(lambda p: amb, "q", max_retries=0).detail is None


def test_reason_stays_none_on_check_results():
    r = booth.check(lambda p: "nope", "q", max_retries=0)
    assert r.reason is None
    assert r.to_dict()["detail"] == r.detail


# --- evidence that is not a collection (#78, #80, #77) ---


def test_non_collection_evidence_raises_a_clear_type_error():
    with pytest.raises(TypeError, match="not int"):
        booth.check_with_evidence("a", 5, lambda a, e: True)


def test_none_evidence_is_no_evidence_and_a_generator_is_accepted():
    r = booth.check_with_evidence("a", None, lambda a, e: True)
    assert (r.status, r.reason) == (booth.UNCERTAIN, booth.NO_EVIDENCE)
    r = booth.check_with_evidence("a", iter(["x"]), lambda a, e: True)
    assert r.status == booth.ACCEPTED


def test_empty_answer_with_none_evidence_checks_evidence_ids_against_zero():
    r = booth.check_with_evidence("", None, lambda a, e: True, evidence_ids=[])
    assert r.reason == booth.EMPTY_ANSWER
    with pytest.raises(ValueError, match="evidence_ids length"):
        booth.check_with_evidence("", None, lambda a, e: True, evidence_ids=["d1"])
