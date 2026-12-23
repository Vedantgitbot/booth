"""Rich comparator results (#61, #86): the threshold boundaries and the exact
result for each outcome, pinned with literal values."""

import pytest

import booth


def _run(scores, **kw):
    return booth.check_with_evidence("a", ["e"], lambda a, e: scores, **kw)


def test_contradiction_exactly_at_its_threshold_blocks():
    r = _run({"support": 1.0, "contradiction": 0.5}, contradiction_threshold=0.5)
    assert (r.status, r.reason) == (booth.BLOCKED, booth.EVIDENCE_CONTRADICTS)
    assert r.detail == "contradiction 0.5 reached contradiction_threshold 0.5"


def test_contradiction_just_below_its_threshold_does_not_block():
    r = _run({"support": 1.0, "contradiction": 0.49}, contradiction_threshold=0.5)
    assert (r.status, r.reason) == (booth.ACCEPTED, None)


def test_support_exactly_at_evidence_threshold_is_accepted():
    r = _run({"support": 0.75, "contradiction": 0.0}, evidence_threshold=0.75)
    assert (r.status, r.reason, r.detail) == (booth.ACCEPTED, None, None)
    assert r.confidence == 0.75


def test_support_just_below_evidence_threshold_is_insufficient():
    r = _run({"support": 0.74, "contradiction": 0.0}, evidence_threshold=0.75)
    assert (r.status, r.reason) == (booth.UNCERTAIN, booth.INSUFFICIENT_SUPPORT)
    assert r.detail == "support 0.74 below evidence_threshold 0.75"
    assert r.checker_failed is False


def test_contradiction_wins_when_both_thresholds_are_met_exactly():
    r = _run(
        {"support": 0.75, "contradiction": 0.5},
        evidence_threshold=0.75,
        contradiction_threshold=0.5,
    )
    assert (r.status, r.reason) == (booth.BLOCKED, booth.EVIDENCE_CONTRADICTS)


def test_dict_result_records_both_thresholds_and_scores():
    r = _run(
        {"support": 0.9, "contradiction": 0.1},
        evidence_threshold=0.8,
        contradiction_threshold=0.6,
    )
    assert r.evidence_agreement == 0.9
    assert r.evidence_contradiction == 0.1
    assert r.evidence_threshold == 0.8
    assert r.contradiction_threshold == 0.6


def test_zero_support_dict_is_uncertain_but_zero_float_is_blocked():
    # Same "no support" signal, different status by design (#61): a scalar
    # score is a verdict, a dict separates "unsupported" from "contradicted".
    d = _run({"support": 0.0, "contradiction": 0.0})
    f = _run(0.0)
    assert (d.status, d.reason) == (booth.UNCERTAIN, booth.INSUFFICIENT_SUPPORT)
    assert (f.status, f.reason) == (booth.BLOCKED, booth.EVIDENCE_DISAGREES)
    assert f.contradiction_threshold is None and f.evidence_contradiction is None


def test_scalar_results_ignore_contradiction_threshold():
    r = _run(0.9, contradiction_threshold=0.0)
    assert r.status == booth.ACCEPTED
    assert r.contradiction_threshold is None


@pytest.mark.parametrize("bad", [True, "0.5", None])
def test_contradiction_threshold_must_be_a_real_number(bad):
    with pytest.raises(TypeError, match="contradiction_threshold"):
        _run(0.9, contradiction_threshold=bad)
