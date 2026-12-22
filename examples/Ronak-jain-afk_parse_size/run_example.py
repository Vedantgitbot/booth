#!/usr/bin/env python3
"""Reply-size parser timing probe for issue #54.

Times BOOTH's parser at doubling reply sizes for four shapes:

1. one huge string field inside valid JSON;
2. a long reasoning trace followed by valid JSON;
3. 1,000 unclosed object openers under the 1,024-level guard, then a long
   tail;
4. repeated 1,000-deep failed objects, a pathological shape that stays under
   the guard but makes the parser try a decode at every '{'.

Shapes 1-3 run up to 4 MiB, as requested in #54. Shape 4 is extra and stops at
262,144 characters by default because it is the slowest shape: 4 MiB can take
minutes.

Run from a checkout, no install needed:

    python examples/Ronak-jain-afk_parse_size/run_example.py

The script uses the public check() path with max_response_chars=None, so the
cap does not affect the timings.
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import booth  # noqa: E402

REPS = 3
SIZES = [16_384 * (2 ** i) for i in range(9)]  # 16 KiB .. 4 MiB
PATHOLOGICAL_SIZES = SIZES[:5]  # up to 262,144 characters


def shape_huge_string(n):
    return json.dumps({
        "ambiguous": False,
        "interpretations": [],
        "chosen_interpretation": None,
        "answer": "x" * n,
        "confidence": 0.9,
    })


def shape_reasoning(n):
    tail = json.dumps({
        "ambiguous": False,
        "interpretations": [],
        "chosen_interpretation": None,
        "answer": "42",
        "confidence": 0.9,
    })
    pad = max(0, n - len(tail))
    return ("reasoning " * (pad // 10 + 1))[:pad] + tail


def shape_unclosed_openers(n):
    prefix = '{"a":' * 1000 + '"'
    pad = max(0, n - len(prefix))
    return prefix + " " * pad


def shape_repeated_deep_failures(n):
    unit = '{"a":' * 1000 + '!' + '}' * 1000
    return (unit * (n // len(unit) + 1))[:n]


SHAPES = [
    ("huge string field", shape_huge_string, SIZES),
    ("reasoning + JSON", shape_reasoning, SIZES),
    ("1,000 unclosed openers", shape_unclosed_openers, SIZES),
    ("repeated deep failures", shape_repeated_deep_failures, PATHOLOGICAL_SIZES),
]


def time_reply(text):
    start = time.perf_counter()
    result = booth.check(
        lambda prompt: text,
        "benchmark",
        max_retries=0,
        max_response_chars=None,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000
    return elapsed_ms, result.attempts[0].parse_ok


def main():
    print(f"python {sys.version.split()[0]}  reps={REPS} (median ms)")
    print(f"{'shape':24s} {'chars':>10s} {'median':>10s} {'min':>10s} {'parse_ok':>9s}")
    for name, make, sizes in SHAPES:
        for n in sizes:
            text = make(n)
            samples = []
            parse_ok = None
            for _ in range(REPS):
                elapsed_ms, parse_ok = time_reply(text)
                samples.append(elapsed_ms)
            print(
                f"{name:24s} {len(text):>10,d} "
                f"{statistics.median(samples):>10.1f} {min(samples):>10.1f} "
                f"{str(parse_ok):>9s}"
            )


if __name__ == "__main__":
    main()
