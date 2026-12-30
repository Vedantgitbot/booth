<p align="center">
  <img
    src="https://raw.githubusercontent.com/Vedantgitbot/booth/main/assets/Booth_logo.png"
    alt="BOOTH logo"
    width="220"
  >
</p>

<h1 align="center">BOOTH</h1>

<p align="center">
  <strong>A lightweight checkpoint layer for AI.</strong>
</p>

<p align="center">
  <a href="https://pypi.org/project/boothpy/">
    <img src="https://img.shields.io/pypi/v/boothpy" alt="PyPI Package">
  </a>
  <a href="https://pypi.org/project/boothpy/">
    <img src="https://img.shields.io/pypi/pyversions/boothpy" alt="Python Versions">
  </a>
  <a href="https://github.com/Vedantgitbot/booth/actions/workflows/tests.yml">
    <img src="https://github.com/Vedantgitbot/booth/actions/workflows/tests.yml/badge.svg" alt="Tests Status">
  </a>
  <a href="https://github.com/Vedantgitbot/booth/blob/main/LICENSE">
    <img src="https://img.shields.io/github/license/Vedantgitbot/booth" alt="MIT License">
  </a>
</p>

<p align="center">
  <a href="https://github.com/Vedantgitbot/booth/blob/main/TUTORIAL.md"><strong>Tutorial</strong></a> &bull;
  <a href="https://github.com/Vedantgitbot/booth/blob/main/COOKBOOK.md"><strong>Cookbook</strong></a> &bull;
  <a href="https://github.com/Vedantgitbot/booth/blob/main/USECASES.md"><strong>Use Cases</strong></a> &bull;
  <a href="https://github.com/Vedantgitbot/booth/blob/main/CHANGELOG.md"><strong>Changelog</strong></a> &bull;
  <a href="https://github.com/Vedantgitbot/booth/blob/main/CONTRIBUTING.md"><strong>Contributing</strong></a> &bull;
  <a href="https://github.com/Vedantgitbot/booth/issues"><strong>Issues</strong></a>
</p>

---

## ⚡ Quickstart

Every application built on an LLM has to answer one question:

> Should my application trust this LLM output?

BOOTH adds a checkpoint between an LLM response and your application's next action. It returns a structured `BoothResult` so your application can decide whether to proceed, reject, or handle uncertainty.

Install BOOTH from PyPI:

```bash
pip install boothpy
```

### Basic checkpoint

Pass your existing model-calling function to `booth.check()`:

```python
import booth

# call_llm is your existing model-calling function. It takes a prompt
# string and returns the model's response as a string.
result = booth.check(call_llm, "What is the capital of France?")

if result.ok:
    print(result.answer)
else:
    print(f"BOOTH returned {result.status}")
```

An accepted result means the configured checks passed. It does not prove that the answer is factually correct.

### Why BOOTH Exists

I had my boarding pass and every sign in front of me, yet I still ended up at the wrong airport gate.
A staff member who knew far less about my trip, but knew exactly what to check, pointed me the right way, and that idea became BOOTH.

[Read the full blog on Substack →](https://substack.com/home/post/p-215310975)

### Reasoning-heavy tasks

The default suffix requests JSON only; for maths and multi-step questions, use `booth.REASONING_SUFFIX` with `booth.check(call_llm, prompt, suffix=booth.REASONING_SUFFIX)` to let the model work before it returns the same JSON object. See [Tutorial §3.9](https://github.com/Vedantgitbot/booth/blob/main/TUTORIAL.md#39-suffix-and-the-prompt-templates) for the trade-offs and custom suffixes; reasoning mode helps only some tasks, as explained in [Troubleshooting entry 10](https://github.com/Vedantgitbot/booth/blob/main/TROUBLESHOOTING.md#10-accuracy-drops-on-reasoning-heavy-tasks-maths-multi-step-questions).

### Provider-native response formats

Pass a synchronous `parse_fn` to `booth.check()` or `booth.acheck()` to parse your provider's raw string into a dictionary containing `answer` and `confidence`. The parser changes extraction, not the prompt, and the model call must still return a string; see [Tutorial §3.7](https://github.com/Vedantgitbot/booth/blob/main/TUTORIAL.md#37-parse_fn) for validation, retry and custom-format details.

---

## 📈 What the benchmarks show

Every example in the repo records a real run. The headline results so far:

| What was tested | Result | Details |
| :--- | :--- | :--- |
| Numeric validation (arithmetic answers) | Caught a wrong currency amount (2.225 USD) that the model stated at confidence 1.0 and that plain `check()` accepted. | [Numeric comparison](https://github.com/Vedantgitbot/booth/tree/main/examples/camerontjs-dot_numeric_comparison) |
| Comparator choice | An NLI comparator matched the authored expectations in 9/10 cases, a keyword matcher in 4/10. | [Comparator comparison](https://github.com/Vedantgitbot/booth/tree/main/examples/camerontjs-dot_compare_fn) |
| Room to reason (Qwen 7B, GSM8K) | 97.5% plain, 35.0% under the JSON-only prompt, 92.5% with room to reason. `suffix=REASONING_SUFFIX` gives that room in one argument. | [Latency and accuracy](https://github.com/Vedantgitbot/booth/tree/main/examples/Vedantgitbot_latency_accuracy) |

Recorded test-suite evidence: [qikly](https://github.com/gal-a/qikly) (by @gal-a) 0.7.0 caught 250 of 253 planted faults in `core.py`; see the [test suite](https://github.com/Vedantgitbot/booth/tree/main/tests).

These are small, documented runs, not accuracy guarantees. Each example's `RESULTS.md` has the setup and the full numbers.

---

## 🎯 Grounding Answers with Evidence

A model can sound confident while giving an answer that contradicts your documents. Self-reported confidence alone cannot establish whether an answer agrees with a policy, retrieved passage, or other source.

`booth.check_with_evidence()` checks a supplied answer against evidence using a comparison function you provide.

### Example: refund-policy answers

In a documented comparison run, the model produced a fabricated `"90 days"` answer without grounding. The policy stated `"45 days"`.

| Answer being evaluated | Relationship to the policy | Intended checkpoint decision |
| :--- | :--- | :--- |
| `"90 days"` | Contradicts the policy's 45-day period | `BLOCKED` if the comparator detects the disagreement |
| `"45 days"` | Matches the policy's stated period | `ACCEPTED` if the comparator confirms agreement |

The checkpoint does not turn `"90 days"` into `"45 days"`. It evaluates the answer your application supplies.

```python
import booth

result = booth.check_with_evidence(
    answer=llm_answer,
    evidence=retrieved_docs,
    compare_fn=your_comparison_function,
)

if result.ok:
    print(f"Grounded answer: {result.answer}")
else:
    print(f"Evidence check returned {result.status}: {result.detail}")
```

Pass `evidence` as a list of strings. A bare string raises `TypeError` (v0.6.3+), and so does a non-collection such as an `int` (v0.6.4+).

> The specific fabricated number can vary between model runs. The important distinction is whether the answer agrees with the supplied evidence.

### The comparator matters

`check_with_evidence()` runs the `compare_fn` you provide. A weak comparator gives a weak check.

The examples include a keyword matcher and an NLI model evaluated on the same inputs, along with failure cases and limitations. NLI, or natural language inference, is used here to assess whether evidence supports or contradicts an answer.

See [Provider Integrations and Examples](#-provider-integrations-and-examples) for the documented runs.

---

## 🌟 Featured

- [Python Weekly, Issue 767](https://www.pythonweekly.com/p/python-weekly-issue-767-october-15-2026) (October 15, 2026)
- [PythonHub on X](https://x.com/PythonHub/status/2114752745504686172)

---

## 🛠️ Checkpoint Modes

BOOTH provides three primary APIs:

| Function | Execution | Purpose |
| :--- | :--- | :--- |
| `booth.check()` | Synchronous | Evaluates model responses for parsing, ambiguity, confidence, and an optional custom validator. Accepts an optional `parse_fn` for provider-native response formats, an optional `suffix=` to change the output instructions, and an optional `max_response_chars` cap (262,144 characters by default). Retries with reconsideration when appropriate. |
| `booth.check_with_evidence()` | Synchronous | Evaluates a supplied answer against application-provided evidence using your comparator. Does not call an LLM itself. |
| `booth.acheck()` | Asynchronous | Async equivalent of `check()`, supporting async model callables and async execution loops. |

Your application owns model access, evidence retrieval, and downstream handling. BOOTH provides the checkpoint decision.

---

## 🚦 Status Codes and Result Inspection

Checkpoint results are returned as structured `BoothResult` objects.

### Status codes

| Status | Outcome | Meaning |
| :--- | :--- | :--- |
| `ACCEPTED` | Success | The applicable checks passed. For `check()`, this includes ambiguity, confidence, and any supplied validator. |
| `REPAIRED` | Success | An earlier attempt failed, but a retry passed. |
| `AMBIGUOUS` | Rejected | The model reported multiple reasonable readings of the question. Returned immediately without retrying. |
| `UNCERTAIN` | Rejected | No acceptable result was obtained. Causes include low confidence, parsing or validation failure, a failed model call, no evidence, insufficient support, or a comparator that fails or returns an invalid score. |
| `BLOCKED` | Rejected | The evidence comparator rejected the answer against the supplied evidence. |

The default confidence threshold for `check()` is `0.7`.

There is no separate status for an unparseable response. A parsing failure is reported as `UNCERTAIN` with `result.method == "parse_failure"`.

For an `UNCERTAIN` result, read `result.detail` (v0.6.4+) for the failure, and inspect `result.method` and `result.call_failed` to distinguish the cause. For evidence checks, also inspect `result.reason`.

### Check the result

```python
result = booth.check(call_llm, "Categorize ticket: Server unreachable")

if result.ok:
    print("Answer:", result.answer)
else:
    print("Status:", result.status)
```

### Unwrap an accepted answer

`unwrap()` returns the answer when the result is successful and raises `BoothRejected` otherwise.

```python
try:
    answer = result.unwrap()
except booth.BoothRejected as exc:
    print(
        f"Rejected with status={exc.result.status}, "
        f"method={exc.result.method}"
    )
```

### Inspect diagnostics

```python
print(result.status)       # For example: ACCEPTED, UNCERTAIN, or AMBIGUOUS
print(result.confidence)   # Confidence score
print(result.method)       # Check or failure category
print(result.detail)       # Why an UNCERTAIN result failed (v0.6.4+)
print(result.call_failed)  # Whether the model-calling function failed
print(result.attempts)     # Attempt objects describing the initial call and retries
```

Failure categories include `ambiguity`, `confidence`, `validation`, and `parse_failure`.

`result.call_failed` helps distinguish an unsuccessful model call, such as a network or API error, from a model response that failed the checkpoint.

---

## 🔌 Provider Integrations and Examples

BOOTH has zero dependencies and is provider-agnostic. Your application supplies the model-calling function, so BOOTH does not require a particular LLM client or provider.

[Browse the runnable integration examples →](https://github.com/Vedantgitbot/booth/tree/main/examples)

Each example folder includes runnable code, recorded console output, and findings from an actual run.

### Provider examples

| Provider or runtime | Model(s) | API(s) demonstrated |
| :--- | :--- | :--- |
| Groq | `llama-3.3-70b-versatile` | `check_with_evidence()` |
| Groq, in a FastAPI endpoint | `openai/gpt-oss-20b` | `acheck()` |
| Hugging Face Transformers (local, CPU) | `Qwen/Qwen3-4B-Instruct-2507` | `check_with_evidence()` |
| Google Gemini | `gemini-3.5-flash-lite` | `check()`, `check_with_evidence()` |
| Anthropic | `claude-3-5-haiku-20241022` | `check_with_evidence()` |
| Ollama / local models | `qwen2.5-coder:7b`, `qwen2.5-coder:3b`, `llama3.2:latest` | `check()`, `acheck()`, `check_with_evidence()` |

For more specialized examples, see [evidence audit metadata](https://github.com/Vedantgitbot/booth/tree/main/examples/YashK2803_audit_record) and [JSON-schema output on a local model](https://github.com/Vedantgitbot/booth/tree/main/examples/rk042_ollama_qwen-3b).

### RAG and comparator studies

| Example | Stack or comparator | Finding |
| :--- | :--- | :--- |
| Local RAG pipeline | LangChain, FAISS, FLAN-T5, and `cross-encoder/nli-deberta-v3-base` | The comparator blocked the wrong answer. It also blocked two correct ones, a useful example of tuning a comparator. |
| Comparator comparison | Keyword matcher vs. `MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli` | On the same 10 authored cases, the comparators matched expectations in 4/10 and 9/10 cases, respectively. One conflicting-evidence case is kept in the write-up as a known limit. |

These are documented example results, not a general accuracy guarantee.

Each example's `RESULTS.md` records what happened: what worked, what didn't, and what was surprising. Including the cases where a check alone wasn't enough shows where each BOOTH feature earns its place.

To contribute an integration, see the [open call for provider examples](https://github.com/Vedantgitbot/booth/issues/2). Any provider, any model, PRs welcome.

---

## 💡 Philosophy

1. Keep the checkpoint small and provider-agnostic. Applications own model access, retrieval, and downstream decisions.
2. Make ambiguity, validation, and confidence separate, ordered checks. Reject invalid data rather than silently coercing it.
3. Expose `result.parsed` and distinct failures; make uncertainty explicit and reconsider based on the reason an attempt failed.
4. Do not pretend agreement is truth. Passing a validator, confidence threshold, or evidence comparator does not establish factual correctness.

---

## 📚 Learn More

| Resource | What it covers |
| :--- | :--- |
| [Tutorial](https://github.com/Vedantgitbot/booth/blob/main/TUTORIAL.md) | Reference for BOOTH's functions, types, properties, and methods. |
| [Cookbook](https://github.com/Vedantgitbot/booth/blob/main/COOKBOOK.md) | Complete recipes for RAG, async, agents, auditing, and failure handling. |
| [Use Cases](https://github.com/Vedantgitbot/booth/blob/main/USECASES.md) | Where BOOTH fits in your architecture, and where it does not. |
| [Changelog](https://github.com/Vedantgitbot/booth/blob/main/CHANGELOG.md) | Releases, bug fixes, and API changes. |
| [Examples](https://github.com/Vedantgitbot/booth/tree/main/examples) | Runnable integrations with documented results. |
| [Troubleshooting](https://github.com/Vedantgitbot/booth/blob/main/TROUBLESHOOTING.md) | Known integration issues and fixes. |
| [Contributing](https://github.com/Vedantgitbot/booth/blob/main/CONTRIBUTING.md) | Bug reports, reproductions, and contribution guidelines. |

---

## 🤝 Contributing

BOOTH is small on purpose. That's a design constraint, not a lack of ambition.

Bug reports and confirmed edge cases are especially valuable.

See [CONTRIBUTING.md](https://github.com/Vedantgitbot/booth/blob/main/CONTRIBUTING.md) for:

- How to report a bug.
- What makes a useful reproduction.
- What "small on purpose" means for feature proposals and pull requests.

Thank you to everyone who has contributed to BOOTH. See the full list of [contributors](https://github.com/Vedantgitbot/booth/graphs/contributors).

---

## 📄 License

This is the official BOOTH repository, maintained by Vedant Brahmbhatt.

BOOTH is released under the MIT License. See [LICENSE](https://github.com/Vedantgitbot/booth/blob/main/LICENSE) for the full text.