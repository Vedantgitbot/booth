"""Tests for BoothResult.explain()."""

import asyncio
import json
import booth as bth
from booth.core import Attempt, BoothResult


def make_response(answer, confidence, **extra):
    """Build a model response in BOOTH's expected JSON format."""
    return json.dumps(
        {
            "answer": answer,
            "confidence": confidence,
            **extra,
        }
    )


# --- Statuses (check() flow) ---


def test_explain_accepted_confidence():
    result = bth.check(
        lambda prompt: make_response("Paris", 0.912345),
        "Capital of France?",
        threshold=0.7,
    )
    assert result.status == bth.ACCEPTED
    assert (
        result.explain()
        == "ACCEPTED | method=confidence | confidence=0.912345 (threshold=0.7)"
    )


def test_explain_repaired():
    responses = iter(
        [
            make_response("London", 0.3),
            make_response("Paris", 0.95),
        ]
    )
    result = bth.check(
        lambda prompt: next(responses),
        "Capital of France?",
        threshold=0.7,
        max_retries=1,
    )
    assert result.status == bth.REPAIRED
    assert (
        result.explain()
        == "REPAIRED | method=confidence | confidence=0.95 (threshold=0.7)"
    )


def test_explain_ambiguous():
    result = bth.check(
        lambda prompt: make_response(
            "Apple",
            0.8,
            ambiguous=True,
            interpretations=["fruit", "company"],
        ),
        "Tell me about Apple",
        threshold=0.7,
    )
    assert result.status == bth.AMBIGUOUS
    assert (
        result.explain()
        == "AMBIGUOUS | method=ambiguity | confidence=0.8 (threshold=0.7)"
    )


def test_explain_uncertain_low_confidence():
    result = bth.check(
        lambda prompt: make_response("Paris", 0.4),
        "Capital of France?",
        threshold=0.7,
        max_retries=0,
    )
    assert result.status == bth.UNCERTAIN
    assert (
        result.explain()
        == "UNCERTAIN | method=confidence | confidence=0.4 (threshold=0.7)"
    )


# --- Failures (parse, validation, call) ---


def test_explain_parse_failure():
    result = bth.check(
        lambda prompt: "not json at all",
        "Capital of France?",
        max_retries=0,
    )
    assert result.status == bth.UNCERTAIN
    assert result.method == "parse_failure"
    assert result.explain() == "UNCERTAIN | method=parse_failure"


def test_explain_validation_failure():
    result = bth.check(
        lambda prompt: make_response("bad", 0.95),
        "Give an integer",
        threshold=0.7,
        max_retries=0,
        validator=lambda ans: (ans.isdigit(), "must be digits"),
    )
    assert result.status == bth.UNCERTAIN
    assert result.method == "validation"
    assert (
        result.explain()
        == "UNCERTAIN | method=validation | confidence=0.95 (threshold=0.7)"
    )


def test_explain_call_failure():
    def boom(prompt):
        raise RuntimeError("timeout")

    result = bth.check(
        boom,
        "Capital of France?",
        max_retries=0,
    )
    assert result.status == bth.UNCERTAIN
    assert result.call_failed is True
    assert result.explain() == "UNCERTAIN | method=parse_failure"


# --- Evidence comparators (float, bool, dict) ---


def test_explain_float_comparator_accepted():
    result = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital of France."],
        lambda answer, evidence: 0.87654321,
        evidence_threshold=0.7,
    )
    assert result.status == bth.ACCEPTED
    assert result.explain() == (
        "ACCEPTED | method=evidence | evidence_agreement=0.87654321 (threshold=0.7)"
    )


def test_explain_float_comparator_blocked():
    result = bth.check_with_evidence(
        "London",
        ["Paris is the capital of France."],
        lambda answer, evidence: 0.2,
        evidence_threshold=0.7,
    )
    assert result.status == bth.BLOCKED
    assert result.explain() == (
        "BLOCKED | method=evidence | reason=EVIDENCE_DISAGREES | evidence_agreement=0.2 (threshold=0.7)"
    )


def test_explain_bool_comparator_accepted_no_threshold():
    result = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital of France."],
        lambda answer, evidence: True,
    )
    assert result.status == bth.ACCEPTED
    assert result.explain() == "ACCEPTED | method=evidence | evidence_agreement=1.0"


def test_explain_bool_comparator_blocked_no_threshold():
    result = bth.check_with_evidence(
        "London",
        ["Paris is the capital of France."],
        lambda answer, evidence: False,
    )
    assert result.status == bth.BLOCKED
    assert result.explain() == (
        "BLOCKED | method=evidence | reason=EVIDENCE_DISAGREES | evidence_agreement=0.0"
    )


def test_explain_dict_comparator_accepted():
    result = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital of France."],
        lambda answer, evidence: {"support": 0.85, "contradiction": 0.1},
        evidence_threshold=0.7,
        contradiction_threshold=0.6,
    )
    assert result.status == bth.ACCEPTED
    assert result.explain() == (
        "ACCEPTED | method=evidence "
        "| evidence_agreement=0.85 (threshold=0.7) "
        "| evidence_contradiction=0.1 (threshold=0.6)"
    )


def test_explain_dict_comparator_contradiction_blocked():
    result = bth.check_with_evidence(
        "London",
        ["Paris is the capital of France."],
        lambda answer, evidence: {"support": 0.25, "contradiction": 0.85},
        evidence_threshold=0.7,
        contradiction_threshold=0.6,
    )
    assert result.status == bth.BLOCKED
    assert result.explain() == (
        "BLOCKED | method=evidence | reason=EVIDENCE_CONTRADICTS "
        "| evidence_agreement=0.25 (threshold=0.7) "
        "| evidence_contradiction=0.85 (threshold=0.6)"
    )


# --- NO_EVIDENCE vs INSUFFICIENT_SUPPORT, and checker failures ---


def test_explain_no_evidence():
    result = bth.check_with_evidence(
        "Paris",
        [],
        lambda answer, evidence: 0.9,
    )
    assert result.reason == bth.NO_EVIDENCE
    assert result.explain() == "UNCERTAIN | method=evidence | reason=NO_EVIDENCE"


def test_explain_insufficient_support():
    result = bth.check_with_evidence(
        "Paris",
        ["Unclear passage."],
        lambda answer, evidence: {"support": 0.3, "contradiction": 0.1},
        evidence_threshold=0.7,
        contradiction_threshold=0.6,
    )
    assert result.reason == bth.INSUFFICIENT_SUPPORT
    assert result.explain() == (
        "UNCERTAIN | method=evidence | reason=INSUFFICIENT_SUPPORT "
        "| evidence_agreement=0.3 (threshold=0.7) "
        "| evidence_contradiction=0.1 (threshold=0.6)"
    )


def test_explain_compare_failed():
    def broken_compare(answer, evidence):
        raise RuntimeError("comparator crashed")

    result = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital of France."],
        broken_compare,
    )
    assert result.checker_failed is True
    assert result.reason == bth.COMPARE_FAILED
    assert result.explain() == "UNCERTAIN | method=evidence | reason=COMPARE_FAILED"


def test_explain_invalid_score():
    result = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital of France."],
        lambda answer, evidence: 1.5,
    )
    assert result.checker_failed is True
    assert result.reason == bth.INVALID_SCORE
    assert result.explain() == "UNCERTAIN | method=evidence | reason=INVALID_SCORE"


# --- acheck() ---


def test_explain_acheck():
    async def async_call(prompt):
        return make_response("Paris", 0.95)

    result = asyncio.run(bth.acheck(async_call, "Capital of France?", threshold=0.8))
    assert result.status == bth.ACCEPTED
    assert (
        result.explain()
        == "ACCEPTED | method=confidence | confidence=0.95 (threshold=0.8)"
    )


# --- Manual BoothResult with no thresholds ---


def test_explain_manual_confidence_without_threshold():
    result = BoothResult(
        answer="Paris",
        status=bth.ACCEPTED,
        confidence=0.88,
        attempts=[
            Attempt(raw_text="...", answer="Paris", confidence=0.88, parse_ok=True)
        ],
    )
    assert result.explain() == "ACCEPTED | method=confidence | confidence=0.88"


def test_explain_manual_evidence_without_thresholds():
    result = BoothResult(
        answer="Paris",
        status=bth.BLOCKED,
        confidence=0.3,
        evidence_agreement=0.3,
        evidence_contradiction=0.8,
        reason=bth.EVIDENCE_CONTRADICTS,
    )
    assert result.explain() == (
        "BLOCKED | method=evidence | reason=EVIDENCE_CONTRADICTS "
        "| evidence_agreement=0.3 | evidence_contradiction=0.8"
    )


if __name__ == "__main__":
    test_explain_accepted_confidence()
    test_explain_repaired()
    test_explain_ambiguous()
    test_explain_uncertain_low_confidence()
    test_explain_parse_failure()
    test_explain_validation_failure()
    test_explain_call_failure()
    test_explain_float_comparator_accepted()
    test_explain_float_comparator_blocked()
    test_explain_bool_comparator_accepted_no_threshold()
    test_explain_bool_comparator_blocked_no_threshold()
    test_explain_dict_comparator_accepted()
    test_explain_dict_comparator_contradiction_blocked()
    test_explain_no_evidence()
    test_explain_insufficient_support()
    test_explain_compare_failed()
    test_explain_invalid_score()
    test_explain_acheck()
    test_explain_manual_confidence_without_threshold()
    test_explain_manual_evidence_without_thresholds()
    print("\nAll BoothResult.explain() smoke tests passed.")
