"""A local evidence checkpoint before forwarding a count claim."""

from typing import Callable, Iterable, Sequence
import re

import booth


def numeric_count_match(answer: str, evidence: Sequence[str]) -> bool:
    """Compare one bounded record-count claim to one authoritative tool result."""
    if len(evidence) != 1:
        return False
    claim = re.fullmatch(r"Processed ([0-9]{1,9}) records\.", answer)
    source = re.fullmatch(r"processed_records=([0-9]{1,9})", evidence[0])
    return bool(claim and source and int(claim[1]) == int(source[1]))


def forward_message(
    message: str, evidence: Iterable[str], send: Callable[[str], None]
) -> booth.BoothResult:
    """Forward only accepted claims; drop blocked and uncheckable messages."""
    result = booth.check_with_evidence(
        answer=message, evidence=evidence, compare_fn=numeric_count_match
    )
    if result.ok:
        assert result.answer is not None
        send(result.answer)
    return result


def main() -> None:
    outbox: list[str] = []
    cases = [
        ("faithful", "Processed 7 records.", ["processed_records=7"]),
        ("contradictory", "Processed 8 records.", ["processed_records=7"]),
        ("question", "What should I process?", []),
    ]
    for name, message, evidence in cases:
        result = forward_message(message, evidence, outbox.append)
        status = result.reason if result.reason == booth.NO_EVIDENCE else result.status
        action = "forwarded" if result.ok else "dropped"
        print(f"{name}: {status} ({action})")
    print(f"forwarded: {outbox}")


if __name__ == "__main__":
    main()
