"""
Smoke test for booth.check() using a mock call_fn — validates the
retry/status/error-handling logic in isolation before wiring up a real
model. Run: python3 tests/test_core.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import booth as bth


def make_mock(sequence):
    """sequence: list of (answer, confidence) tuples, one per call."""
    calls = {"n": 0}

    def call_fn(prompt):
        i = calls["n"]
        calls["n"] += 1
        answer, confidence = sequence[min(i, len(sequence) - 1)]
        return json.dumps({"answer": answer, "confidence": confidence})

    return call_fn


def test_accepted_first_try_custom_threshold():
    call_fn = make_mock([("Paris", 0.95)])
    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.ACCEPTED, r.status
    assert r.answer == "Paris"
    assert r.n_attempts == 1
    assert r.ok is True
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: accepted on first try")


def test_accepted_first_try_default_threshold():
    call_fn = make_mock([("Paris", 0.95)])
    r = bth.check(call_fn, "Capital of France?", max_retries=1)
    assert r.status == bth.ACCEPTED, r.status
    assert r.answer == "Paris"
    assert r.n_attempts == 1
    assert r.ok is True
    assert r.confidence_threshold == 0.7
    assert r.evidence_threshold is None
    print("PASS: accepted on first try")


def test_repaired_on_retry():
    call_fn = make_mock([("maybe Lyon?", 0.4), ("Paris", 0.9)])
    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.REPAIRED, r.status
    assert r.answer == "Paris"
    assert r.n_attempts == 2
    assert r.ok is True
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: repaired after retry")


def test_retry_prompt_shows_previous_answer():
    seen_prompts = []

    def call_fn(prompt):
        seen_prompts.append(prompt)
        i = len(seen_prompts)
        if i == 1:
            return json.dumps({"answer": "Lyon", "confidence": 0.3})
        return json.dumps({"answer": "Paris", "confidence": 0.9})

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert len(seen_prompts) == 2
    assert seen_prompts[0] != seen_prompts[1]
    assert (
        "Lyon" in seen_prompts[1]
    ), "retry prompt should reference the previous answer"
    assert (
        "0.3" in seen_prompts[1]
    ), "retry prompt should reference the previous confidence"
    assert r.status == bth.REPAIRED
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print(
        "PASS: retry prompt references previous answer (reconsideration, not resampling)"
    )


def test_uncertain_after_exhausting_retries_custom_threshold():
    call_fn = make_mock([("maybe Lyon?", 0.4), ("possibly Marseille?", 0.5)])
    r = bth.check(call_fn, "Capital of France?", threshold=0.6, max_retries=1)
    assert r.status == bth.UNCERTAIN, r.status
    assert r.n_attempts == 2
    assert r.answer == "possibly Marseille?"
    assert r.ok is False
    assert (
        r.all_parse_failed is False
    ), "these attempts parsed fine, just low confidence"
    assert r.confidence_threshold == 0.6
    assert r.evidence_threshold is None
    print("PASS: uncertain after exhausting retries")


def test_uncertain_after_exhausting_retries_default_threshold():
    call_fn = make_mock([("maybe Lyon?", 0.4), ("possibly Marseille?", 0.5)])
    r = bth.check(call_fn, "Capital of France?", max_retries=1)
    assert r.status == bth.UNCERTAIN, r.status
    assert r.n_attempts == 2
    assert r.answer == "possibly Marseille?"
    assert r.ok is False
    assert (
        r.all_parse_failed is False
    ), "these attempts parsed fine, just low confidence"
    assert r.confidence_threshold == 0.7
    assert r.evidence_threshold is None
    print("PASS: uncertain after exhausting retries")


def test_malformed_response_treated_as_low_confidence_custom_threshold():
    def call_fn(prompt):
        return "I think it's Paris but I won't give you JSON."

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.UNCERTAIN, r.status
    assert (
        r.answer is None
    ), "answer must be None on total parse failure, not raw model text"
    assert r.all_parse_failed is True
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: malformed response -> uncertain, answer=None, no crash")


def test_malformed_response_treated_as_low_confidence_default_threshold():
    def call_fn(prompt):
        return "I think it's Paris but I won't give you JSON."

    r = bth.check(call_fn, "Capital of France?", max_retries=1)
    assert r.status == bth.UNCERTAIN, r.status
    assert (
        r.answer is None
    ), "answer must be None on total parse failure, not raw model text"
    assert r.all_parse_failed is True
    assert r.confidence_threshold == 0.7
    assert r.evidence_threshold is None
    print("PASS: malformed response -> uncertain, answer=None, no crash")


def test_max_retries_zero_means_single_shot():
    call_fn = make_mock([("Paris", 0.5)])
    r = bth.check(call_fn, "Capital of France?", threshold=0.6, max_retries=0)
    assert r.status == bth.UNCERTAIN, r.status
    assert r.n_attempts == 1
    assert r.confidence_threshold == 0.6
    assert r.evidence_threshold is None
    print("PASS: max_retries=0 -> exactly one attempt")


def test_call_fn_exception_does_not_crash():
    calls = {"n": 0}

    def flaky_call_fn(prompt):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("simulated network blip")
        return json.dumps({"answer": "Paris", "confidence": 0.9})

    r = bth.check(flaky_call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.REPAIRED, r.status
    assert r.answer == "Paris"
    assert r.attempts[0].error is not None
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: call_fn exception on attempt 1 handled, recovers on retry")


def test_call_fn_exception_every_attempt_returns_uncertain_not_crash():
    def always_fails(prompt):
        raise TimeoutError("simulated timeout")

    r = bth.check(always_fails, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.UNCERTAIN, r.status
    assert r.answer is None
    assert all(a.error is not None for a in r.attempts)
    assert r.all_parse_failed is True
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: call_fn fails every attempt -> UNCERTAIN, no crash")


def test_exception_raw_text_carries_error_too():
    """raw_text should not be empty on an exception — anything that only
    logs raw_text (and ignores the separate `error` field) still needs
    to see what went wrong."""

    def always_fails(prompt):
        raise TimeoutError("simulated timeout")

    r = bth.check(always_fails, "Capital of France?", threshold=0.5, max_retries=0)
    assert (
        r.attempts[0].raw_text != ""
    ), "raw_text should contain the error, not be blank"
    assert "TimeoutError" in r.attempts[0].raw_text
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: raw_text carries error text on exception, not blank")


def test_confidence_out_of_range_is_rejected_not_clamped():
    """An out-of-range confidence (e.g. 1.5, 17, -3) violates the
    contract we asked the model to follow. Clamping it into range would
    silently turn a malformed response into a falsely maximal-confidence
    one — worse than surfacing the failure. It must be treated as
    unparseable, not repaired into 1.0."""
    call_fn = make_mock([("Paris", 17)])
    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=0)
    assert r.status == bth.UNCERTAIN, r.status
    assert (
        r.answer is None
    ), "out-of-range confidence must not be silently clamped into an accepted answer"
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: out-of-range confidence (17) rejected as unparseable, not clamped")


def test_confidence_non_numeric_treated_as_unparseable():
    def call_fn(prompt):
        return json.dumps({"answer": "Paris", "confidence": "very confident"})

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=0)
    assert r.status == bth.UNCERTAIN, r.status
    assert r.answer is None
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: non-numeric confidence -> unparseable, no crash on float()")


def test_json_with_surrounding_commentary_still_parses():
    def call_fn(prompt):
        return (
            "Sure, here is my answer.\n"
            '{"answer": "Paris", "confidence": 0.92}\n'
            "Let me know if you need anything else!"
        )

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=0)
    assert r.status == bth.ACCEPTED, r.status
    assert r.answer == "Paris"
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: JSON with surrounding commentary still parses via fallback")


def test_on_attempt_callback_fires_for_every_attempt():
    log = []
    call_fn = make_mock([("Lyon", 0.3), ("Paris", 0.9)])
    r = bth.check(
        call_fn,
        "Capital of France?",
        threshold=0.5,
        max_retries=1,
        on_attempt=lambda i, a: log.append((i, a.confidence)),
    )
    assert log == [(0, 0.3), (1, 0.9)], log
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: on_attempt callback fires with correct index/confidence per attempt")


def test_invalid_threshold_raises():
    try:
        bth.check(lambda p: "{}", "q", threshold=1.5)
        assert False, "expected ValueError"
    except ValueError:
        print("PASS: threshold out of [0,1] raises ValueError")


def test_negative_max_retries_raises():
    try:
        bth.check(lambda p: "{}", "q", max_retries=-1)
        assert False, "expected ValueError"
    except ValueError:
        print("PASS: negative max_retries raises ValueError")


def test_ambiguous_question_returns_ambiguous_status():
    """Based on a real observed case: 'capital of Georgia' silently
    resolved to Tbilisi (country) at 0.93 confidence, indistinguishable
    from an unambiguous question. The model, when asked to flag
    ambiguity first, should now surface it instead."""

    def call_fn(prompt):
        return json.dumps(
            {
                "ambiguous": True,
                "interpretations": [
                    "Georgia (US state) -> Atlanta",
                    "Georgia (country) -> Tbilisi",
                ],
                "chosen_interpretation": "Georgia (country) -> Tbilisi",
                "answer": "Tbilisi",
                "confidence": 0.93,
            }
        )

    r = bth.check(
        call_fn, "What is the capital of Georgia?", threshold=0.5, max_retries=1
    )
    assert r.status == bth.AMBIGUOUS, r.status
    assert r.ok is False, "AMBIGUOUS must not be treated as a safe-to-show result"
    assert r.answer == "Tbilisi"
    assert len(r.interpretations) == 2
    assert r.n_attempts == 1, "ambiguity should short-circuit, not retry"
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: ambiguous question (capital of Georgia) -> AMBIGUOUS, not ACCEPTED")


def test_ambiguous_metric_question_returns_ambiguous_status():
    """Based on a real observed case: 'largest bank' silently resolved
    to ICBC (by assets) at high confidence, with no signal that
    market-cap gives a different answer (JPMorgan Chase)."""

    def call_fn(prompt):
        return json.dumps(
            {
                "ambiguous": True,
                "interpretations": [
                    "Largest by total assets -> ICBC",
                    "Largest by market capitalization -> JPMorgan Chase",
                ],
                "chosen_interpretation": "Largest by total assets -> ICBC",
                "answer": "Industrial and Commercial Bank of China (ICBC)",
                "confidence": 0.9,
            }
        )

    r = bth.check(call_fn, "What's the largest bank?", threshold=0.5, max_retries=1)
    assert r.status == bth.AMBIGUOUS, r.status
    assert r.ok is False
    assert any("market cap" in i.lower() for i in r.interpretations)
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: ambiguous metric question (largest bank) -> AMBIGUOUS, not ACCEPTED")


def test_unambiguous_question_still_verifies_normally():
    """Sanity check: adding ambiguity detection must not break the
    ordinary case. 'Capital of France' should still just be ACCEPTED."""

    def call_fn(prompt):
        return json.dumps(
            {
                "ambiguous": False,
                "interpretations": [],
                "chosen_interpretation": None,
                "answer": "Paris",
                "confidence": 0.99,
            }
        )

    r = bth.check(
        call_fn, "What is the capital of France?", threshold=0.5, max_retries=1
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.ok is True
    assert r.ambiguous is False
    assert r.interpretations == []
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print(
        "PASS: unambiguous question still resolves ACCEPTED normally with the extended schema"
    )


def test_ambiguous_field_missing_defaults_to_not_ambiguous():
    """Backward compatibility: a response that omits 'ambiguous'
    entirely (e.g. from a model that doesn't perfectly follow the
    schema) should not crash, and should not be treated as ambiguous
    by default."""

    def call_fn(prompt):
        return json.dumps({"answer": "Paris", "confidence": 0.95})

    r = bth.check(
        call_fn, "What is the capital of France?", threshold=0.5, max_retries=0
    )
    assert r.status == bth.ACCEPTED, r.status
    assert r.ambiguous is False
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: missing 'ambiguous' field defaults to False, no crash")


def test_ambiguous_overrides_low_confidence_too():
    """An ambiguous question with LOW confidence should still report
    AMBIGUOUS, not fall through to UNCERTAIN — ambiguity is checked
    before the confidence gate."""

    def call_fn(prompt):
        return json.dumps(
            {
                "ambiguous": True,
                "interpretations": ["reading A", "reading B"],
                "chosen_interpretation": "reading A",
                "answer": "some answer",
                "confidence": 0.3,
            }
        )

    r = bth.check(call_fn, "some ambiguous question", threshold=0.5, max_retries=1)
    assert r.status == bth.AMBIGUOUS, r.status
    assert r.n_attempts == 1, "should not retry even though confidence was also low"
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print(
        "PASS: ambiguity is checked before the confidence gate, even at low confidence"
    )


# --- New: parse-failure-specific retry prompt + all_parse_failed ---


def test_parse_failure_retry_prompt_differs_from_confidence_retry_prompt():
    """A parse failure and a low-confidence answer must not produce the
    same retry prompt. Previously _next_prompt() sent the exact same
    prompt on parse failure as attempt 1 — a model with a stable
    formatting habit (markdown fences, chatty preamble) could burn
    every retry failing identically, with no signal to correct course."""
    seen_prompts = []

    def call_fn(prompt):
        seen_prompts.append(prompt)
        return "Sure! I think the answer is Paris, but here's no JSON."

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert len(seen_prompts) == 2
    assert (
        seen_prompts[0] != seen_prompts[1]
    ), "retry prompt after parse failure must differ from the original"
    assert "could not be parsed" in seen_prompts[1]
    assert r.status == bth.UNCERTAIN
    assert r.all_parse_failed is True
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print(
        "PASS: parse-failure retry prompt explicitly names the failure, distinct from confidence retry"
    )


def test_parse_failure_then_recovery_still_repairs():
    """A model that fails to parse on attempt 1 but recovers on attempt
    2 (after seeing the format-failure prompt) should REPAIR normally —
    the new prompt path must not break the happy-path recovery case."""
    seen_prompts = []

    def call_fn(prompt):
        seen_prompts.append(prompt)
        if len(seen_prompts) == 1:
            return "no JSON here, sorry"
        return json.dumps({"answer": "Paris", "confidence": 0.95})

    r = bth.check(call_fn, "Capital of France?", threshold=0.5, max_retries=1)
    assert r.status == bth.REPAIRED, r.status
    assert r.answer == "Paris"
    assert r.all_parse_failed is False
    assert r.confidence_threshold == 0.5
    assert r.evidence_threshold is None
    print("PASS: recovery after a parse failure still reports REPAIRED")


def test_all_parse_failed_false_when_no_attempts_made():
    """Edge case: an empty attempts list (not reachable through the
    public API today, but BoothResult can in principle be constructed
    directly) must not raise on all_parse_failed."""
    r = bth.BoothResult(answer=None, status=bth.UNCERTAIN, attempts=[])
    assert r.all_parse_failed is False
    assert r.confidence_threshold is None
    assert r.evidence_threshold is None
    print("PASS: all_parse_failed is False (not an error) with an empty attempts list")


if __name__ == "__main__":
    test_accepted_first_try_custom_threshold()
    test_accepted_first_try_default_threshold()
    test_repaired_on_retry()
    test_retry_prompt_shows_previous_answer()
    test_uncertain_after_exhausting_retries_custom_threshold()
    test_uncertain_after_exhausting_retries_default_threshold()
    test_malformed_response_treated_as_low_confidence_custom_threshold()
    test_malformed_response_treated_as_low_confidence_default_threshold()
    test_max_retries_zero_means_single_shot()
    test_call_fn_exception_does_not_crash()
    test_call_fn_exception_every_attempt_returns_uncertain_not_crash()
    test_exception_raw_text_carries_error_too()
    test_confidence_out_of_range_is_rejected_not_clamped()
    test_confidence_non_numeric_treated_as_unparseable()
    test_json_with_surrounding_commentary_still_parses()
    test_on_attempt_callback_fires_for_every_attempt()
    test_invalid_threshold_raises()
    test_negative_max_retries_raises()
    test_ambiguous_question_returns_ambiguous_status()
    test_ambiguous_metric_question_returns_ambiguous_status()
    test_unambiguous_question_still_verifies_normally()
    test_ambiguous_field_missing_defaults_to_not_ambiguous()
    test_ambiguous_overrides_low_confidence_too()
    test_parse_failure_retry_prompt_differs_from_confidence_retry_prompt()
    test_parse_failure_then_recovery_still_repairs()
    test_all_parse_failed_false_when_no_attempts_made()
    print("\nAll smoke tests passed.")
