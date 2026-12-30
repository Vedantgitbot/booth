"""v0.6.4: behaviours that qikly 0.7.0 showed no test checked. Each test pins an
input and the result it must give."""

import pytest

import booth
from booth.core import _MAX_FAILED_DECODE_ATTEMPTS

GOOD = '{"answer": "final", "confidence": 0.9}'
BAD_OPENER = '{"x":!}'  # closed: an unclosed opener stops the scan (#119)


def _check(raw):
    return booth.check(lambda prompt: raw, "q", max_retries=0)


def test_empty_evidence_with_evidence_ids_raises_before_compare_fn():
    calls = []

    def compare(answer, evidence):
        calls.append(1)
        return 1.0

    with pytest.raises(ValueError, match="evidence_ids length"):
        booth.check_with_evidence("Paris", [], compare, evidence_ids=["d1"])
    assert calls == []


def test_empty_evidence_with_empty_evidence_ids_is_no_evidence():
    result = booth.check_with_evidence(
        "Paris", [], lambda a, e: 1.0, evidence_ids=[]
    )
    assert result.reason == booth.NO_EVIDENCE
    assert result.evidence_ids == []
    assert result.evidence_count == 0


def test_failed_decode_cap_is_the_documented_256():
    # The docs say 256, so pin the number itself, not just the constant.
    assert _MAX_FAILED_DECODE_ATTEMPTS == 256
    assert _check(BAD_OPENER * 255 + GOOD).status == booth.ACCEPTED
    assert _check(BAD_OPENER * 256 + GOOD).status == booth.UNCERTAIN
