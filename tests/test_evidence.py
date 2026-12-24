"""
Smoke test for booth.check_with_evidence() — the Path A evidence gate.
Pure function, no LLM/network calls, so these tests use plain reference
compare_fn implementations. Run: python3 tests/test_evidence.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import booth as bth


def keyword_overlap_compare(answer: str, evidence):
    """Reference float compare_fn: word overlap ratio."""
    answer_words = set(answer.lower().split())
    evidence_words = set(" ".join(evidence).lower().split())
    if not answer_words:
        return 0.0
    return len(answer_words & evidence_words) / len(answer_words)


def strict_bool_compare(answer: str, evidence):
    """Reference bool compare_fn: exact substring match."""
    return answer.lower() in " ".join(evidence).lower()


def failing_compare(answer: str, evidence):
    raise ValueError("comparison computation failed internally")


def out_of_range_compare(answer: str, evidence):
    return 5.0  # violates the documented [0.0, 1.0] contract


def non_numeric_compare(answer: str, evidence):
    return "very confident"  # violates the documented bool|float contract


def test_accepted_float_above_threshold():
    r = bth.check_with_evidence(
        answer="Paris is the capital of France",
        evidence=["The capital of France is Paris"],
        compare_fn=keyword_overlap_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.ok is True
    assert r.confidence >= 0.5
    assert r.evidence_agreement == r.confidence
    assert r.ambiguous is False
    assert r.attempts == []
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.5
    print("PASS: float score above threshold -> ACCEPTED")


def test_blocked_float_below_threshold():
    r = bth.check_with_evidence(
        answer="Tokyo is the capital of France",
        evidence=["France's capital city is Paris."],
        compare_fn=keyword_overlap_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.BLOCKED, r.status
    assert r.ok is False
    assert r.confidence < 0.5
    assert r.evidence_agreement == r.confidence
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.5
    print("PASS: float score below threshold -> BLOCKED")


def test_score_equal_to_threshold_is_accepted():
    """Only a score *below* evidence_threshold is BLOCKED (TUTORIAL 7.5),
    so a score exactly at the threshold must pass."""
    r = bth.check_with_evidence(
        answer="Paris is the capital of France",
        evidence=["The capital of France is Paris"],
        compare_fn=lambda answer, evidence: 0.8,
        evidence_threshold=0.8,
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.confidence == 0.8
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.8
    print("PASS: score equal to evidence_threshold -> ACCEPTED")


class _FakeNumpyFloat(float):
    """Stand-in for numpy.float64 without a numpy dependency: a numeric
    numpy type that is not a bool, so it must be compared against
    evidence_threshold rather than treated as pass/fail."""


_FakeNumpyFloat.__module__ = "numpy"
_FakeNumpyFloat.__qualname__ = "float64"
_FakeNumpyFloat.__name__ = "float64"


def test_numpy_float_score_is_compared_not_treated_as_bool():
    r = bth.check_with_evidence(
        answer="Tokyo is the capital of France",
        evidence=["France's capital city is Paris."],
        compare_fn=lambda answer, evidence: _FakeNumpyFloat(0.5),
        evidence_threshold=0.8,
    )
    assert r.status == bth.BLOCKED, r.status
    assert r.reason == bth.EVIDENCE_DISAGREES, r.reason
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.8
    print(
        "PASS: numpy.float64-shaped score below threshold -> BLOCKED, not a bool pass"
    )


def test_accepted_bool_true_custom_threshold():
    r = bth.check_with_evidence(
        answer="paris",
        evidence=["France's capital city is Paris."],
        compare_fn=strict_bool_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.ok is True
    assert r.confidence == 1.0
    assert r.evidence_agreement == 1.0
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: compare_fn returning True -> ACCEPTED, confidence=1.0")


def test_accepted_bool_true_default_threshold():
    r = bth.check_with_evidence(
        answer="paris",
        evidence=["France's capital city is Paris."],
        compare_fn=strict_bool_compare,
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.ok is True
    assert r.confidence == 1.0
    assert r.evidence_agreement == 1.0
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: compare_fn returning True -> ACCEPTED, confidence=1.0")


def test_bool_false_bypasses_threshold_even_at_zero():
    """Regression test for the core edge case: a bool False must
    ALWAYS produce BLOCKED, even when evidence_threshold is set to
    0.0. If bools were compared like floats, False -> 0.0 and
    0.0 >= 0.0 would incorrectly pass."""
    r = bth.check_with_evidence(
        answer="Berlin",
        evidence=["France's capital city is Paris."],
        compare_fn=strict_bool_compare,
        evidence_threshold=0.0,
    )
    assert r.status == bth.BLOCKED, r.status
    assert r.ok is False
    assert r.confidence == 0.0
    assert r.evidence_agreement == 0.0
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: bool False -> BLOCKED even with evidence_threshold=0.0")


def test_empty_answer_is_uncertain_custom_threshold():
    r = bth.check_with_evidence(
        answer="",
        evidence=["some evidence"],
        compare_fn=strict_bool_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: empty answer -> UNCERTAIN")


def test_empty_answer_is_uncertain_default_threshold():
    r = bth.check_with_evidence(
        answer="",
        evidence=["some evidence"],
        compare_fn=strict_bool_compare,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: empty answer -> UNCERTAIN")


def test_empty_evidence_is_uncertain():
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=[],
        compare_fn=strict_bool_compare,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: empty evidence -> UNCERTAIN")


def test_compare_fn_exception_is_uncertain_not_raised_custom_threshold():
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=["France's capital city is Paris."],
        compare_fn=failing_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: compare_fn raising an exception -> UNCERTAIN, no crash")


def test_compare_fn_exception_is_uncertain_not_raised_default_threshold():
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=["France's capital city is Paris."],
        compare_fn=failing_compare,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: compare_fn raising an exception -> UNCERTAIN, no crash")


def test_out_of_range_float_is_uncertain_not_clamped_custom_threshold():
    """A compare_fn returning e.g. 5.0 violates the documented
    [0.0, 1.0] contract. Must be treated as a failed comparison, not
    silently clamped or compared as-is against evidence_threshold —
    same principle as check()'s refusal to clamp out-of-range
    self-reported confidence."""
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=["France's capital city is Paris."],
        compare_fn=out_of_range_compare,
        evidence_threshold=0.5,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: out-of-range float score (5.0) -> UNCERTAIN, not clamped")


def test_out_of_range_float_is_uncertain_not_clamped_default_threshold():
    """A compare_fn returning e.g. 5.0 violates the documented
    [0.0, 1.0] contract. Must be treated as a failed comparison, not
    silently clamped or compared as-is against evidence_threshold —
    same principle as check()'s refusal to clamp out-of-range
    self-reported confidence."""
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=["France's capital city is Paris."],
        compare_fn=out_of_range_compare,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence is None
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: out-of-range float score (5.0) -> UNCERTAIN, not clamped")


def test_non_numeric_return_is_uncertain():
    r = bth.check_with_evidence(
        answer="Paris",
        evidence=["France's capital city is Paris."],
        compare_fn=non_numeric_compare,
    )
    assert r.status == bth.UNCERTAIN, r.status
    assert r.ok is False
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: non-numeric, non-bool compare_fn return -> UNCERTAIN, no crash")


def test_invalid_evidence_threshold_raises():
    try:
        bth.check_with_evidence(
            "Paris", ["evidence"], strict_bool_compare, evidence_threshold=1.5
        )
        assert False, "expected ValueError"
    except ValueError:
        print("PASS: evidence_threshold out of [0,1] raises ValueError")


def test_result_fields_are_path_b_defaults():
    """ambiguous / interpretations / attempts must always be the
    Path-B-shaped defaults for an evidence result — they don't apply
    to this path, and callers should be able to rely on that."""
    r = bth.check_with_evidence(
        answer="Paris is the capital of France",
        evidence=["France's capital is Paris."],
        compare_fn=keyword_overlap_compare,
        evidence_threshold=0.5,
    )
    assert r.ambiguous is False
    assert r.interpretations == []
    assert r.attempts == []
    assert r.n_attempts == 0
    assert r.all_parse_failed is False
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.5
    print("PASS: non-applicable Path B fields are always defaults on evidence results")


def test_threshold_and_evidence_threshold_are_independent():
    """Sanity check that check()'s `threshold` param and
    check_with_evidence()'s `evidence_threshold` are genuinely separate
    — passing one does not affect the other's function."""
    r_strict = bth.check_with_evidence(
        answer="Tokyo is the capital of France",
        evidence=["France's capital city is Paris."],
        compare_fn=keyword_overlap_compare,
        evidence_threshold=0.9,
    )
    r_lenient = bth.check_with_evidence(
        answer="Tokyo is the capital of France",
        evidence=["France's capital city is Paris."],
        compare_fn=keyword_overlap_compare,
        evidence_threshold=0.1,
    )
    assert r_strict.status == bth.BLOCKED
    assert r_lenient.status == bth.ACCEPTED
    assert (
        r_strict.confidence == r_lenient.confidence
    ), "same compare_fn score, different thresholds"
    assert r_strict.confidence_threshold is r_lenient.confidence_threshold is None
    assert r_strict.evidence_threshold == 0.9
    assert r_lenient.evidence_threshold == 0.1
    print(
        "PASS: evidence_threshold independently controls pass/fail for the same score"
    )


def test_result_records_comparator_threshold_and_evidence_metadata():
    def my_scorer(answer, evidence):
        return 0.85

    r = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital.", "France's capital is Paris."],
        compare_fn=my_scorer,
        evidence_threshold=0.75,
        evidence_ids=["doc-1", "doc-2"],
    )
    assert r.status == bth.ACCEPTED
    assert r.comparator == "my_scorer"
    assert r.evidence_threshold == 0.75
    assert r.evidence_ids == ["doc-1", "doc-2"]
    assert r.evidence_count == 2
    assert r.confidence_threshold is None
    d = r.to_dict()
    assert d["comparator"] == "my_scorer"
    assert d["evidence_threshold"] == 0.75
    assert d["evidence_ids"] == ["doc-1", "doc-2"]
    assert d["evidence_count"] == 2
    assert d["confidence_threshold"] is None

    # Explicit comparator label overrides __name__
    r2 = bth.check_with_evidence(
        "Paris",
        ["Paris is the capital."],
        compare_fn=lambda a, e: True,
        comparator="nli-deberta-v3",
    )
    assert r2.status == bth.ACCEPTED
    assert r2.comparator == "nli-deberta-v3"
    assert r2.evidence_threshold is None
    assert r2.evidence_ids is None
    assert r2.evidence_count == 1
    assert r2.to_dict()["comparator"] == "nli-deberta-v3"
    assert r2.confidence_threshold is None


def test_evidence_ids_validation_and_all_paths():
    import pytest

    # Bare str/bytes/bytearray rejected with TypeError
    for bad in ("doc-1", b"doc-1", bytearray(b"doc-1")):
        with pytest.raises(TypeError, match="evidence_ids"):
            bth.check_with_evidence(
                "Paris", ["Paris"], lambda a, e: 1.0, evidence_ids=bad
            )

    # Non-string items rejected with TypeError
    with pytest.raises(TypeError, match="only strings"):
        bth.check_with_evidence("Paris", ["Paris"], lambda a, e: 1.0, evidence_ids=[123])  # type: ignore[list-item]

    # Length mismatch raises ValueError before compare_fn runs
    called = False

    def spy(answer, evidence):
        nonlocal called
        called = True
        return 1.0

    with pytest.raises(ValueError, match="length"):
        bth.check_with_evidence("Paris", ["a", "b"], spy, evidence_ids=["doc-1"])
    assert not called

    # Generator evidence works and counts materialized length
    gen_res = bth.check_with_evidence(
        "Paris",
        (s for s in ("Paris is the capital.", "France.")),
        spy,
        evidence_ids=["g1", "g2"],
    )
    assert gen_res.evidence_count == 2
    assert gen_res.evidence_ids == ["g1", "g2"]
    assert gen_res.comparator == "spy"
    assert gen_res.evidence_threshold == 0.7
    assert gen_res.confidence_threshold is None

    # Error paths record metadata with evidence_threshold=None
    empty_ans = bth.check_with_evidence("   ", ["a"], spy, evidence_ids=["d1"])
    assert empty_ans.reason == bth.EMPTY_ANSWER
    assert empty_ans.evidence_threshold is None
    assert empty_ans.comparator == "spy"
    assert empty_ans.evidence_ids == ["d1"]
    assert empty_ans.confidence_threshold is None

    no_ev = bth.check_with_evidence("Paris", [], spy, evidence_ids=[])
    assert no_ev.reason == bth.NO_EVIDENCE
    assert no_ev.evidence_threshold is None
    assert no_ev.evidence_count == 0
    assert no_ev.evidence_ids == []
    assert no_ev.confidence_threshold is None

    def boom(answer, evidence):
        raise RuntimeError("scorer down")

    comp_fail = bth.check_with_evidence("Paris", ["a"], boom, evidence_ids=["d1"])
    assert comp_fail.reason == bth.COMPARE_FAILED
    assert comp_fail.evidence_threshold is None
    assert comp_fail.comparator == "boom"
    assert comp_fail.evidence_count == 1
    assert comp_fail.evidence_ids == ["d1"]
    assert comp_fail.confidence_threshold is None

    inv_score = bth.check_with_evidence(
        "Paris", ["a"], lambda a, e: 1.5, evidence_ids=["d1"]
    )
    assert inv_score.reason == bth.INVALID_SCORE
    assert inv_score.evidence_threshold is None
    assert inv_score.evidence_count == 1
    assert inv_score.confidence_threshold is None

    blocked = bth.check_with_evidence(
        "Paris", ["a"], lambda a, e: 0.2, evidence_threshold=0.8, evidence_ids=["d1"]
    )
    assert blocked.status == bth.BLOCKED
    assert blocked.evidence_threshold == 0.8
    assert blocked.evidence_count == 1
    assert blocked.evidence_ids == ["d1"]
    assert blocked.confidence_threshold is None

    # Async compare_fn still raises TypeError (never returns BoothResult)
    async def async_cmp(answer, evidence):
        return 1.0

    with pytest.raises(TypeError, match="synchronous"):
        bth.check_with_evidence("Paris", ["a"], async_cmp, evidence_ids=["d1"])


def test_comparator_type_check_defaults_and_empty_answer_evidence_ids():
    import functools
    import pytest

    # Non-str / non-None comparator raises TypeError
    for bad in (123, True, ["name"]):
        with pytest.raises(TypeError, match="comparator must be a str or None"):
            bth.check_with_evidence("Paris", ["Paris"], lambda a, e: 1.0, comparator=bad)  # type: ignore[arg-type]

    # Default comparator falls back to compare_fn.__name__:
    # lambda -> "<lambda>", partial / callable object -> None
    lam_res = bth.check_with_evidence("Paris", ["Paris"], lambda a, e: 1.0)
    assert lam_res.comparator == "<lambda>"

    def base_cmp(answer, evidence, weight=1.0):
        return weight

    partial_res = bth.check_with_evidence(
        "Paris", ["Paris"], functools.partial(base_cmp, weight=1.0)
    )
    assert partial_res.comparator is None

    class CallableScorer:
        def __call__(self, answer, evidence):
            return 1.0

    callable_res = bth.check_with_evidence("Paris", ["Paris"], CallableScorer())
    assert callable_res.comparator is None

    # Explicit comparator= overrides partial / callable object
    named_res = bth.check_with_evidence(
        "Paris", ["Paris"], CallableScorer(), comparator="custom_scorer"
    )
    assert named_res.comparator == "custom_scorer"

    # Empty-answer path also rejects evidence_ids length mismatch
    with pytest.raises(ValueError, match="evidence_ids length"):
        bth.check_with_evidence(
            "   ", ["a", "b"], lambda a, e: 1.0, evidence_ids=["d1"]
        )
    with pytest.raises(ValueError, match="evidence_ids length"):
        bth.check_with_evidence("", [], lambda a, e: 1.0, evidence_ids=["d1"])
    # Non-collection evidence has no length: it counts as 0, so a
    # non-empty evidence_ids is the documented length mismatch, not
    # a raw TypeError from len() (issue #76).
    for bad_evidence in (123, None, True, object()):
        with pytest.raises(
            ValueError,
            match=r"evidence_ids length \(1\) does not match evidence length \(0\)",
        ):
            bth.check_with_evidence(
                "", bad_evidence, lambda a, e: 1.0, evidence_ids=["d1"]
            )
        r = bth.check_with_evidence("", bad_evidence, lambda a, e: 1.0, evidence_ids=[])
        assert r.status == bth.UNCERTAIN, r.status
        assert r.reason == bth.EMPTY_ANSWER, r.reason
        assert r.confidence_threshold is None


def test_non_empty_answer_rejects_non_collection_evidence():
    import pytest

    called = False

    def compare(answer, evidence):
        nonlocal called
        called = True
        return 1.0

    for bad_evidence in (5, True, object()):
        type_name = type(bad_evidence).__name__
        with pytest.raises(
            TypeError,
            match=rf"evidence must be an iterable of strings, not {type_name}",
        ):
            bth.check_with_evidence("Paris", bad_evidence, compare)  # type: ignore[arg-type]
    assert called is False

    # None with a non-empty answer still returns NO_EVIDENCE.
    none_res = bth.check_with_evidence("Paris", None, compare)  # type: ignore[arg-type]
    assert none_res.status == bth.UNCERTAIN
    assert none_res.reason == bth.NO_EVIDENCE
    assert called is False
    assert none_res.confidence_threshold is None
    assert none_res.evidence_threshold is None


def test_rich_comparator_support_accepts_and_records_scores():
    r = bth.check_with_evidence(
        "Paris is the capital of France",
        ["France's capital is Paris."],
        lambda answer, evidence: {
            "support": 0.91,
            "contradiction": 0.12,
            "neutral": 0.0,
        },
        evidence_threshold=0.8,
        contradiction_threshold=0.7,
    )
    assert r.status == bth.ACCEPTED
    assert r.confidence == 0.91
    assert r.evidence_agreement == 0.91
    assert r.evidence_contradiction == 0.12
    assert r.evidence_threshold == 0.8
    assert r.contradiction_threshold == 0.7
    assert r.confidence_threshold is None
    data = r.to_dict()
    assert data["evidence_contradiction"] == 0.12
    assert data["contradiction_threshold"] == 0.7
    assert data["confidence_threshold"] is None
    assert data["evidence_threshold"] == 0.8


def test_rich_comparator_contradiction_blocks_even_with_high_support():
    r = bth.check_with_evidence(
        "The contract allows 90 days' notice.",
        ["The contract requires 30 days' notice."],
        lambda answer, evidence: {
            "support": 0.99,
            "contradiction": 0.96,
            "neutral": 0.0,
        },
        evidence_threshold=0.5,
        contradiction_threshold=0.7,
    )
    assert r.status == bth.BLOCKED
    assert r.reason == bth.EVIDENCE_CONTRADICTS
    assert r.evidence_agreement == 0.99
    assert r.evidence_contradiction == 0.96
    assert r.confidence == 0.99
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    assert r.contradiction_threshold == 0.7


def test_rich_comparator_uses_separate_contradiction_threshold():
    r = bth.check_with_evidence(
        "claim",
        ["evidence"],
        lambda answer, evidence: {"support": 0.9, "contradiction": 0.6},
        evidence_threshold=0.8,
        contradiction_threshold=0.65,
    )
    assert r.status == bth.ACCEPTED
    assert r.contradiction_threshold == 0.65
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.8


def test_rich_comparator_all_neutral_is_uncertain():
    r = bth.check_with_evidence(
        "claim",
        ["unrelated passage"],
        lambda answer, evidence: {"support": 0.0, "contradiction": 0.0, "neutral": 1.0},
    )
    assert r.status == bth.UNCERTAIN
    assert r.reason == bth.INSUFFICIENT_SUPPORT
    assert r.evidence_agreement == 0.0
    assert r.evidence_contradiction == 0.0
    assert r.confidence_threshold is None
    assert r.evidence_threshold == 0.7


def test_rich_comparator_invalid_or_missing_scores_are_uncertain():
    import pytest

    invalid_results = [
        {"support": 0.8},
        {"contradiction": 0.1},
        {"support": 1.1, "contradiction": 0.1},
        {"support": 0.8, "contradiction": -0.1},
        {"support": 0.8, "contradiction": 0.1, "neutral": float("nan")},
        {"support": True, "contradiction": 0.1},
    ]
    for scores in invalid_results:
        r = bth.check_with_evidence("claim", ["evidence"], lambda a, e: scores)
        assert r.status == bth.UNCERTAIN, (scores, r.status)
        assert r.reason == bth.INVALID_SCORE, (scores, r.reason)
        assert r.checker_failed is True
        assert r.evidence_threshold is None
        assert r.contradiction_threshold is None
        assert r.confidence_threshold is None


def test_rich_comparator_rejects_numpy_bool_scores():
    try:
        import numpy as np

        numpy_true = np.bool_(True)
    except ImportError:

        class NumpyBoolStandIn:
            def __bool__(self):
                return True

        NumpyBoolStandIn.__module__ = "numpy"
        NumpyBoolStandIn.__name__ = "bool_"
        numpy_true = NumpyBoolStandIn()

    r = bth.check_with_evidence(
        "claim",
        ["evidence"],
        lambda answer, evidence: {"support": numpy_true, "contradiction": 0.1},
        evidence_threshold=0.8,
        contradiction_threshold=0.6,
    )
    assert r.status == bth.UNCERTAIN
    assert r.reason == bth.INVALID_SCORE
    assert r.checker_failed is True
    assert r.evidence_threshold is None
    assert r.contradiction_threshold is None
    assert r.confidence_threshold is None


def test_invalid_contradiction_threshold_raises():
    import pytest

    with pytest.raises(ValueError, match="contradiction_threshold"):
        bth.check_with_evidence(
            "claim",
            ["evidence"],
            lambda a, e: {"support": 1.0, "contradiction": 0.0},
            contradiction_threshold=1.5,
        )
    with pytest.raises(TypeError, match="contradiction_threshold"):
        bth.check_with_evidence(
            "claim",
            ["evidence"],
            lambda a, e: True,
            contradiction_threshold=True,
        )


if __name__ == "__main__":
    test_accepted_float_above_threshold()
    test_blocked_float_below_threshold()
    test_score_equal_to_threshold_is_accepted()
    test_numpy_float_score_is_compared_not_treated_as_bool()
    test_accepted_bool_true_custom_threshold()
    test_accepted_bool_true_default_threshold()
    test_bool_false_bypasses_threshold_even_at_zero()
    test_empty_answer_is_uncertain_custom_threshold()
    test_empty_answer_is_uncertain_default_threshold()
    test_empty_evidence_is_uncertain()
    test_compare_fn_exception_is_uncertain_not_raised_custom_threshold()
    test_compare_fn_exception_is_uncertain_not_raised_default_threshold()
    test_out_of_range_float_is_uncertain_not_clamped_custom_threshold()
    test_out_of_range_float_is_uncertain_not_clamped_default_threshold()
    test_non_numeric_return_is_uncertain()
    test_invalid_evidence_threshold_raises()
    test_result_fields_are_path_b_defaults()
    test_threshold_and_evidence_threshold_are_independent()
    test_result_records_comparator_threshold_and_evidence_metadata()
    test_evidence_ids_validation_and_all_paths()
    test_comparator_type_check_defaults_and_empty_answer_evidence_ids()
    test_non_empty_answer_rejects_non_collection_evidence()
    test_rich_comparator_support_accepts_and_records_scores()
    test_rich_comparator_contradiction_blocks_even_with_high_support()
    test_rich_comparator_uses_separate_contradiction_threshold()
    test_rich_comparator_all_neutral_is_uncertain()
    test_rich_comparator_invalid_or_missing_scores_are_uncertain()
    test_rich_comparator_rejects_numpy_bool_scores()
    test_invalid_contradiction_threshold_raises()
    print("\nAll check_with_evidence smoke tests passed.")
