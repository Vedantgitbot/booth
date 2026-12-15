"""v0.7.0: behaviours in the new max_response_chars code that qikly showed no
test checked. Each test pins the boundary that was only described in prose."""

import booth


def _truncate_outcome(size, limit):
    text = "x" * size
    result = booth.check(
        lambda prompt: text, "q", max_retries=0, max_response_chars=limit
    )
    assert result.status == booth.UNCERTAIN
    assert result.method == "parse_failure"
    return text, result.attempts[0].raw_text


def test_truncation_only_happens_when_it_saves_at_least_one_character():
    # Just over the limit the full reply is kept, because the truncation
    # marker would make the stored text no shorter. Once the reply is long
    # enough that truncating saves space, it is truncated, and the stored text
    # is then strictly shorter than the reply. A reply of exactly the size
    # where the two forms are equal in length is kept whole.
    limit = 100
    kept_sizes = []
    truncated_sizes = []
    for size in range(limit + 1, limit + 150):
        text, stored = _truncate_outcome(size, limit)
        if stored == text:
            kept_sizes.append(size)
        else:
            truncated_sizes.append(size)
            assert len(stored) < size
            assert stored.startswith(text[:limit])
            assert "truncated" in stored

    assert kept_sizes and truncated_sizes
    # kept first, then truncated, with no interleaving
    assert max(kept_sizes) + 1 == min(truncated_sizes)
    # the first truncated reply is exactly one character longer than its
    # stored form, so the boundary is not off by one in either direction
    first = min(truncated_sizes)
    _, stored = _truncate_outcome(first, limit)
    assert len(stored) == first - 1
