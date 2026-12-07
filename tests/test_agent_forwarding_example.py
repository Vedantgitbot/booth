"""The forwarding example checks evidence before sending anything."""

import importlib.util
from pathlib import Path

import booth
import pytest


def load_example():
    path = Path(__file__).resolve().parents[1] / "examples/agent_forwarding/run_example.py"
    spec = importlib.util.spec_from_file_location("agent_forwarding_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("count", [0, 7, 42])
def test_faithful_count_is_forwarded_once(count):
    example = load_example()
    sent = []
    answer = f"Processed {count} records."
    result = example.forward_message(answer, [f"processed_records={count}"], sent.append)
    assert result.status == booth.ACCEPTED
    assert sent == [answer]


@pytest.mark.parametrize("answer,evidence,reason", [
    ("Processed 8 records.", ["processed_records=7"], booth.EVIDENCE_DISAGREES),
    ("What should I process?", [], booth.NO_EVIDENCE),
    ("Processed 7 records.", ["processed_records=7", "processed_records=8"], booth.EVIDENCE_DISAGREES),
    ("Processed 7 records and sent them.", ["processed_records=7"], booth.EVIDENCE_DISAGREES),
    ("Processed 7 records.", ["unrelated_count=7"], booth.EVIDENCE_DISAGREES),
])
def test_unsupported_messages_are_not_forwarded(answer, evidence, reason):
    example = load_example()
    sent = []
    result = example.forward_message(answer, evidence, sent.append)
    assert not result.ok
    assert result.reason == reason
    assert sent == []


def test_demo_reports_accepted_blocked_and_no_evidence(capsys):
    example = load_example()
    example.main()
    assert capsys.readouterr().out.splitlines() == [
        "faithful: ACCEPTED (forwarded)",
        "contradictory: BLOCKED (dropped)",
        "question: NO_EVIDENCE (dropped)",
        "forwarded: ['Processed 7 records.']",
    ]
