"""Regression for a local comparator returning an integer too large for float."""

import pytest

import booth


@pytest.mark.parametrize(
    "score",
    [10**400, -(10**400), 10**5000, -(10**5000)],
    ids=["positive", "negative", "positive-beyond-display-limit", "negative-beyond-display-limit"],
)
def test_scalar_conversion_overflow_returns_invalid_score(score):
    result = booth.check_with_evidence(
        "a", ["b"], lambda a, e: score,
        comparator="synthetic", evidence_ids=["d1"],
    )
    assert result.status == booth.UNCERTAIN
    assert result.reason == booth.INVALID_SCORE
    assert result.detail == "compare_fn returned a value too large to convert to float"
    assert result.confidence is None
    assert result.evidence_agreement is None
    assert result.checker_failed is True
    assert result.evidence_threshold is None
    assert result.comparator == "synthetic"
    assert result.evidence_ids == ["d1"]
    assert result.evidence_count == 1


@pytest.mark.parametrize(
    "score,status,reason,confidence,threshold,detail",
    [
        (0.9, booth.ACCEPTED, None, 0.9, 0.7, None),
        (0.2, booth.BLOCKED, booth.EVIDENCE_DISAGREES, 0.2, 0.7,
         "score 0.2 below evidence_threshold 0.7"),
        (1, booth.ACCEPTED, None, 1.0, 0.7, None),
        (True, booth.ACCEPTED, None, 1.0, None, None),
        ("x", booth.UNCERTAIN, booth.INVALID_SCORE, None, None,
         "compare_fn returned a non-numeric value: 'x'"),
    ],
)
def test_existing_scalar_score_behavior_is_unchanged(
    score, status, reason, confidence, threshold, detail,
):
    result = booth.check_with_evidence(
        "a", ["b"], lambda a, e: score,
        comparator="synthetic", evidence_ids=["d1"],
    )
    assert (result.status, result.reason, result.confidence) == (status, reason, confidence)
    assert result.evidence_agreement == confidence
    assert result.evidence_threshold == threshold
    assert result.detail == detail
    assert result.comparator == "synthetic"
    assert result.evidence_ids == ["d1"]
    assert result.evidence_count == 1
