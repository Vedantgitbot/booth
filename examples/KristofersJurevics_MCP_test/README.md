# Check a message before forwarding it

This is a plain-Python simulation of a checked agent handoff, not a real MCP integration.
It is not a security gate.

From the repository root, with the checkout installed:

```bash
python -m pip install -e '.[dev]'
python examples/KristofersJurevics_MCP_test/run_example.py
pytest -q examples/KristofersJurevics_MCP_test/test_forwarding.py
```

The example makes no network or model calls and adds no dependencies. The
`outbox.append` callback stands in for forwarding to another agent or MCP
server. The same checkpoint belongs before a real transport's send call.

```text
faithful: ACCEPTED (forwarded)
contradictory: BLOCKED (dropped)
question: NO_EVIDENCE (dropped)
forwarded: ['Processed 7 records.']
```

## Claim, source and comparator

The answer is the claim `Processed 7 records.`. Its evidence is the original
tool result `processed_records=7`, supplied by the caller, not reconstructed
from the claim. `numeric_count_match` compares the integer counts exactly.
It accepts only that sentence and key format, with non-negative counts of
one to nine ASCII digits and exactly one evidence item. Unsupported wording,
a different field, an additional claim or multiple sources is rejected.

This is a deliberately narrow comparator, not an accuracy benchmark or a
natural-language entailment model. It cannot verify the tool result itself.
The caller must choose the authoritative source; supplying an untrusted
claim as its own evidence defeats the point.

## What gets forwarded

Only `result.ok` reaches the send callback. A contradiction is `BLOCKED`;
this example drops it rather than retrying with the same unsupported claim.
Questions and plans without evidence produce `NO_EVIDENCE` (an `UNCERTAIN`
result), so they are dropped too. A real application can route such messages
to a separate planning channel, but should make that exception explicit.

This is not a security gate: it does not detect prompt injection, malicious
payloads or leaked data. Transport authentication and authorization are
separate responsibilities.

## Async callers

`check_with_evidence` runs synchronously. An async `compare_fn` raises
`TypeError`; `acheck` is for model-calling checks and is not an async twin of
this evidence check. The cheap numeric comparator can run directly inside
async agent code. A slow comparator blocks the event loop: offload the
checkpoint to a worker (for example with `asyncio.to_thread` on Python 3.9+)
and await it before sending, or design a separate async evidence API. This
example does not add that API or an MCP SDK.
