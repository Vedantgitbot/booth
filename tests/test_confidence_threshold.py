
"""Tests for confidence_threshold recording in BoothResult."""

import asyncio
import json

import booth as bth
from booth.core import BoothResult


def make_response(answer, confidence, **extra):
    """Build a model response in BOOTH's expected JSON format."""
    return json.dumps({
        "answer": answer,
        "confidence": confidence,
        **extra,
    })


def test_check_accepted_records_custom_confidence_threshold():
    def call_fn(prompt):
        return make_response("Paris", 0.95)

    result = bth.check(
        call_fn,
        "What is the capital of France?",
        threshold=0.5,
        max_retries=0,
    )

    assert result.status == bth.ACCEPTED
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None
    assert result.to_dict()["confidence_threshold"] == 0.5


def test_check_repaired_records_custom_confidence_threshold():
    responses = iter([
        make_response("London", 0.3),
        make_response("Paris", 0.95),
    ])

    def call_fn(prompt):
        return next(responses)

    result = bth.check(
        call_fn,
        "What is the capital of France?",
        threshold=0.5,
        max_retries=1,
    )

    assert result.status == bth.REPAIRED
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None


def test_check_ambiguous_records_custom_confidence_threshold():
    def call_fn(prompt):
        return make_response(
            "Paris",
            0.95,
            ambiguous=True,
            interpretations=["Paris, France", "Paris, Texas"],
        )

    result = bth.check(
        call_fn,
        "Which Paris?",
        threshold=0.5,
        max_retries=1,
    )

    assert result.status == bth.AMBIGUOUS
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None


def test_check_uncertain_low_confidence_records_custom_threshold():
    def call_fn(prompt):
        return make_response("Paris", 0.3)

    result = bth.check(
        call_fn,
        "What is the capital of France?",
        threshold=0.5,
        max_retries=0,
    )

    assert result.status == bth.UNCERTAIN
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None


def test_check_failed_call_records_custom_confidence_threshold():
    def call_fn(prompt):
        raise RuntimeError("Simulated model failure")

    result = bth.check(
        call_fn,
        "What is the capital of France?",
        threshold=0.5,
        max_retries=0,
    )

    assert result.status == bth.UNCERTAIN
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None


def test_acheck_records_custom_confidence_threshold():
    async def call_fn(prompt):
        return make_response("Paris", 0.95)

    result = asyncio.run(
        bth.acheck(
            call_fn,
            "What is the capital of France?",
            threshold=0.5,
            max_retries=0,
        )
    )

    assert result.status == bth.ACCEPTED
    assert result.confidence_threshold == 0.5
    assert result.evidence_threshold is None


def test_check_default_confidence_threshold_is_recorded():
    def call_fn(prompt):
        return make_response("Paris", 0.95)

    result = bth.check(
        call_fn,
        "What is the capital of France?",
        max_retries=0,
    )

    assert result.status == bth.ACCEPTED
    assert result.confidence_threshold == 0.7
    assert result.evidence_threshold is None


def test_check_with_evidence_leaves_confidence_threshold_none():
    def compare_fn(answer, evidence):
        return 0.9

    result = bth.check_with_evidence(
        answer="Paris",
        evidence=["Paris is the capital of France."],
        compare_fn=compare_fn,
        evidence_threshold=0.7,
    )

    assert result.status == bth.ACCEPTED
    assert result.confidence_threshold is None
    assert result.evidence_threshold == 0.7
    assert result.to_dict()["confidence_threshold"] is None


def test_manually_constructed_booth_result_defaults_confidence_threshold_to_none():
    result = BoothResult(
        answer="Paris",
        status=bth.ACCEPTED,
    )

    assert result.confidence_threshold is None
    assert result.to_dict()["confidence_threshold"] is None

if __name__ == "__main__":
    test_check_accepted_records_custom_confidence_threshold()
    test_check_repaired_records_custom_confidence_threshold()
    test_check_ambiguous_records_custom_confidence_threshold()
    test_check_uncertain_low_confidence_records_custom_threshold()
    test_check_failed_call_records_custom_confidence_threshold()
    test_acheck_records_custom_confidence_threshold()
    test_check_default_confidence_threshold_is_recorded()
    test_check_with_evidence_leaves_confidence_threshold_none()
    test_manually_constructed_booth_result_defaults_confidence_threshold_to_none()
    print("\nAll confidence_threshold smoke tests passed.")
