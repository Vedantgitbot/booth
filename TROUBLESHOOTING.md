# Troubleshooting

Known gotchas collected from real integration runs in `examples/`. Each entry follows the same shape: **symptom → cause → what to do**, with a link to where it was observed.

The runs behind these entries used BOOTH 0.4.9 to 0.5.4. Entries 1, 3 and 4 were updated for v0.5.4, which added `call_failed`; entry 9 describes v0.5.5 and was extended for v0.6.2, entry 11 describes v0.6.2, entries 12 and 13 describe v0.6.3, and entry 15 describes v0.6.4. Entry 10 comes from the benchmark in issues #32 and #33 (BOOTH 0.5.8, with the parser change from 0.5.9) and was rewritten for v0.6.0, which added `suffix=`. If a later release changes behavior, the [CHANGELOG](CHANGELOG.md) is the source of truth.

## Contents

1. [`check()` returns `UNCERTAIN` with `answer=None` and no visible error](#1-check-returns-uncertain-with-answernone-and-no-visible-error)

2. [Wrong answers come back `ACCEPTED` with confidence 1.0](#2-wrong-answers-come-back-accepted-with-confidence-10)

3. [404 / "model not found" from the provider](#3-404--model-not-found-from-the-provider)

4. [401 with a new-style API key](#4-401-with-a-new-style-api-key)

5. [An ambiguous question was not flagged `AMBIGUOUS`](#5-an-ambiguous-question-was-not-flagged-ambiguous)

6. [`check_with_evidence()` accepts answers it should block](#6-check_with_evidence-accepts-answers-it-should-block)

7. [A correct short answer is `BLOCKED` by an NLI comparator](#7-a-correct-short-answer-is-blocked-by-an-nli-comparator)

8. [Conflicting evidence still comes back `ACCEPTED`](#8-conflicting-evidence-still-comes-back-accepted)

9. [`TypeError: validator must be callable`](#9-typeerror-validator-must-be-callable)

10. [Accuracy drops on reasoning-heavy tasks](#10-accuracy-drops-on-reasoning-heavy-tasks-maths-multi-step-questions)

11. [A reply is rejected for a repeated key or a non-finite answer](#11-a-reply-is-rejected-for-a-repeated-key-or-a-non-finite-answer)

12. [`check_with_evidence()` raises `TypeError` for a bare string as evidence](#12-check_with_evidence-raises-typeerror-for-a-bare-string-as-evidence)

13. [A long reply is rejected for exceeding `max_response_chars`](#13-a-long-reply-is-rejected-for-exceeding-max_response_chars)
14. [The last valid JSON object wins, including echoed untrusted text](#14-the-last-valid-json-object-wins-including-echoed-untrusted-text)

15. [A parse failure says the JSON scan stopped after 256 failed decode attempts](#15-a-parse-failure-says-the-json-scan-stopped-after-256-failed-decode-attempts)

16. [A reply that used to be accepted is now a parse failure, although it contains a valid-looking object](#16-a-reply-that-used-to-be-accepted-is-now-a-parse-failure-although-it-contains-a-valid-looking-object)

---

## 1. `check()` returns `UNCERTAIN` with `answer=None` and no visible error

**Symptom.** Every call returns `status="UNCERTAIN"`, `answer=None`, `confidence=None`, often with `attempts=2`. Nothing is raised or printed, so a real failure can look the same as the model genuinely being unsure.

**Cause.** If `call_fn` raises (bad API key, retired model name, network error, quota), `check()` / `acheck()` catch the exception, treat it as a failed attempt, retry, and finally return `UNCERTAIN`. Before v0.5.4 nothing on the result told you this had happened (see [#9](https://github.com/Vedantgitbot/booth/issues/9) for the history). From v0.5.4, `result.call_failed` is `True` when `call_fn` itself failed.

**What to do.** Check `result.call_failed` first:

```python

result = booth.check(call_llm, "What is the capital of France?")

if result.call_failed:

    print("call_fn failed (bad key, retired model, network error?), not a model judgment")

elif not result.ok:

    print(f"Genuinely rejected: status={result.status}, method={result.method}")

```

From v0.6.4, `result.detail` holds the error text, so `print(result.detail)` is enough. On earlier versions, pass `on_attempt=` and print each attempt's error:

```python

def show_error(i, attempt):

    if attempt.error:

        print(f"[attempt {i + 1}] {attempt.error}")

result = booth.check(call_llm, "What is the capital of France?", on_attempt=show_error)

```

If you are on v0.5.3 or earlier, upgrade (`pip install -U boothpy`), or use the rule of thumb: `UNCERTAIN` with `answer=None` and `attempts > 1` usually means an exception inside `call_fn`, so look there before blaming the model. In any version you can also call your `call_fn` once directly, outside BOOTH, to see the raw error.

**Seen in:** [`examples/AkashGoswamy_gemini`](examples/AkashGoswamy_gemini) (401 for a bad key, 404 for a retired model; see also [#8](https://github.com/Vedantgitbot/booth/pull/8)). That run was on 0.5.2, before `call_failed` existed.

---

## 2. Wrong answers come back `ACCEPTED` with confidence 1.0

**Symptom.** The model gives a factually wrong answer, and `check()` returns `ACCEPTED` with `confidence=1.0`.

**Cause.** The confidence value is self-reported by the model; BOOTH does not verify it. `check()` checks format and internal consistency (parseable output, confidence above the threshold, no ambiguity flag), not facts. This is expected behavior, not a bug. In one run on a local 7B model (`qwen2.5-coder:7b`), all three wrong answers still came back with `confidence: 1.0`.

**What to do.** Do not treat `ok=True` from `check()` as "the answer is true". If you have ground truth, use `check_with_evidence()` to compare the answer against it.

**Seen in:** [`examples/Maintythehuman_ollama`](examples/Maintythehuman_ollama).

---

## 3. 404 / "model not found" from the provider

**Symptom.** An example copied from another folder or an older tutorial fails with a 404 or "model not found", often looking like a plain `UNCERTAIN` (see entry 1).

**Cause.** Provider model names get retired. During the Gemini example, `gemini-2.5-flash-lite` stopped being available to new users, and the API returned a 404 pointing to `gemini-3.5-flash-lite` instead.

**What to do.** Do not assume a model name in an older example is still valid. Check the provider's current model list, and make the model configurable (for example through an environment variable) so a rename is a one-line change. If `result.call_failed` is `True`, the problem is in your `call_fn` (model name, key, network), not in BOOTH.

**Seen in:** [`examples/AkashGoswamy_gemini`](examples/AkashGoswamy_gemini).

---

## 4. 401 with a new-style API key

**Symptom.** `401 UNAUTHENTICATED` (for example `ACCESS_TOKEN_TYPE_UNSUPPORTED`) even though the key was copied correctly.

**Cause.** Newer provider key formats may not be understood by older SDK versions. In the Gemini example, a new-style key (prefix `AQ.` instead of `AIza`) worked after upgrading the SDK, although the tester notes a deleted key may also have been the cause, so the exact fix is not certain. A deleted or wrong key also returns a 401, so rule that out first.

**What to do.** Upgrade the provider SDK (`pip install -U <sdk>`), confirm the key is the one currently loaded in your environment, and run it once outside BOOTH to separate a key problem from a BOOTH problem. Inside BOOTH, `result.call_failed` (entry 1) tells you the failure came from `call_fn`, and `on_attempt=` shows the error text.

**Seen in:** [`examples/AkashGoswamy_gemini`](examples/AkashGoswamy_gemini).

---

## 5. An ambiguous question was not flagged `AMBIGUOUS`

**Symptom.** The same kind of ambiguous question is flagged `AMBIGUOUS` in one setup and passes through unflagged in another. For example, "What is the capital of Georgia?" (the country or the US state) was not flagged against a local 7B model, which simply picked one interpretation, while a vague question in the Gemini example was flagged correctly.

**Cause.** Ambiguity detection relies on the model noticing the ambiguity and saying so in its response. It is model-dependent and not guaranteed. This is a limitation of the approach, not inconsistent behavior from BOOTH itself.

**What to do.** Do not rely on `AMBIGUOUS` as a complete safety net for vague input. Check `result.status` or `result.ambiguous`, not `confidence`, when detecting it: in one run the ambiguous case came back with `confidence=1.0` and the explanation sitting in `.answer`. Where it matters, disambiguate the question before sending it.

**Seen in:** [`examples/Maintythehuman_ollama`](examples/Maintythehuman_ollama) (Georgia question not flagged), [`examples/AkashGoswamy_gemini`](examples/AkashGoswamy_gemini) (a different vague question flagged `AMBIGUOUS`).

---

## 6. `check_with_evidence()` accepts answers it should block

**Symptom.** An answer that contradicts your evidence is `ACCEPTED`.

**Cause.** `check_with_evidence()` only runs the `compare_fn` you give it. A weak comparator gives a weak checkpoint. BOOTH can detect a `compare_fn` that crashes or returns something unusable (`result.checker_failed`), but not one that runs fine with bad logic. See [USECASES.md §27](USECASES.md).

**What to do.** Test your `compare_fn` on its own with answers you know should pass and fail, including a deliberately wrong one, before wiring it in. Simple keyword or stance checks are fine for demos; use an embedding, entailment, or LLM-judge comparison for real use. See entries 7 and 8 for what to watch for with entailment comparators.

**Seen in:** [`examples/AkashGoswamy_gemini`](examples/AkashGoswamy_gemini) (simple refund-stance check) and [`examples/opencode13241-eng_anthropic`](examples/opencode13241-eng_anthropic) (lexical phrase matching), whose RESULTS.md files both list their comparison logic as a limitation.

---

## 7. A correct short answer is `BLOCKED` by an NLI comparator

**Symptom.** With an entailment-based `compare_fn`, answers like `"No"` or `"9 AM to 5 PM"` are `BLOCKED` with a score near zero, even though they are correct. Correct full sentences that need a small inference can also score low (one run scored `"The library closes at 5 PM"` at 0.168 against evidence saying it is open 9 AM to 5 PM).

**Cause.** NLI models judge whether the evidence entails a full-sentence claim. A fragment has no claim to judge, and the question that gives it meaning is not part of the comparison. This is a limit of the comparator, not of BOOTH.

**What to do.** Rewrite short answers into full sentences before comparing (for example by including the question), score against single sentences rather than a whole chunk, and test your comparator on correct answers as well as wrong ones. Do not lower the threshold just to rescue a handful of examples. At a 0.70 threshold, scores of 0.168 and 0.004 both block, so look at the scores before you decide the threshold is wrong.

**Seen in:** [`examples/Harithalakshmikt_langchain_flan`](examples/Harithalakshmikt_langchain_flan).

---

## 8. Conflicting evidence still comes back `ACCEPTED`

**Symptom.** One retrieved passage supports the answer and another contradicts it, yet `check_with_evidence()` returns `ACCEPTED`.

**Cause.** `compare_fn` returns a single number. A comparator that takes the maximum entailment score across passages reports the supporting passage and drops the contradicting one. In the example run, one passage had `p(entail)≈0.994` and another `p(contradict)≈0.997`, and the score handed to BOOTH was 0.994.

**What to do.** Decide how your comparator should treat conflicts and encode it in the score, for example by lowering the score when a passage contradicts the answer. Be careful: evidence that covers other subjects can look like a contradiction to an NLI model (in the same example, a scope-swapped passage was labelled contradiction at about 0.75), so a strict rule can block correct answers. Test it on correct answers as well as wrong ones, and keep a conflicting-evidence case in your own tests.

**Seen in:** [`examples/camerontjs-dot_compare_fn`](examples/camerontjs-dot_compare_fn), where this is kept as a documented failure.

---

## 9. `TypeError: validator must be callable`

**Symptom.** `check()` or `acheck()` raises `TypeError` before any LLM call is made, either `validator must be callable, got <type>` or (from v0.6.2) `validator must be synchronous. Resolve anything asynchronous before calling check() or acheck() and pass a plain sync function.`

**Cause.** From v0.5.5, a non-callable `validator` is rejected upfront. Before that it failed every attempt and returned `UNCERTAIN`, after spending all retries. The usual mistake is passing the result of calling a function (a `bool` or a `tuple`) instead of the function itself.

From v0.6.2, an `async def` validator is rejected the same way. Before, it was only caught after the model had answered, and the failure text went into the retry prompt as if the model were at fault, which cost a second call. A validator is never awaited, so an async one cannot work.

**What to do.** Pass the function: `validator=is_valid` rather than `validator=is_valid(answer)`. If the check needs asynchronous work, do that work before calling BOOTH and pass a plain synchronous function. A lambda that wraps an async function passes the upfront check, because BOOTH cannot see inside it. It is caught at run time instead and recorded as a failed validation.

---

## 10. Accuracy drops on reasoning-heavy tasks (maths, multi-step questions)

**Symptom.** `booth.check()` gets fewer questions right than the same model called directly, mostly on questions that need working out (maths word problems, multi-step reasoning).

**Cause.** BOOTH's prompt ends with "Output ONLY the JSON object, nothing else." A small model may skip its step-by-step reasoning and answer straight away. In the benchmark in `examples/Vedantgitbot_latency_accuracy` on `qwen2.5:7b`, GSM8K accuracy fell from 97.5% to 35.0% under the JSON-only prompt, and replies shrank from about 261 to 36 tokens. Letting the model reason before the JSON brought GSM8K back to 92.5%. On `gemma3:12b` the shorter replies did not reproduce (about 247 against 220 tokens), and the larger cost was the `AMBIGUOUS` gate: 11 questions were rejected, 10 of them on TruthfulQA. The samples are small, so treat these as a signal and not a measurement. Details are in the example's `RESULTS.md` and in issue [#33](https://github.com/Vedantgitbot/booth/issues/33).

In these runs the model's self-reported confidence and its `AMBIGUOUS` flag did not separate right answers from wrong ones (see entries 2 and 5).

**What to do.**

1. Measure on your own model: `python examples/Vedantgitbot_latency_accuracy/run_example.py --model <tag>`, then compare the plain and BOOTH arms.
2. If your tasks need reasoning, give the model room to reason before the JSON. From v0.6.0, pass `suffix=booth.REASONING_SUFFIX`:

```python
import booth

result = booth.check(
    call_llm,
    "What is half of 12 * 4?",
    suffix=booth.REASONING_SUFFIX,
)
```

`REASONING_SUFFIX` asks for the same JSON object as the default, but lets the model think first and put the JSON last. BOOTH uses the last valid top-level JSON object in the reply, so reasoning text before it is fine, and any draft object inside that reasoning is ignored. The text before the object is kept in `attempt.pre_json_text` if you want to log it.

The same suffix is sent on the first call and on every retry. With a custom suffix, the parse-failure retry no longer says "no commentary", so it does not contradict a suffix that asks for reasoning.

To write your own, pass any non-empty string. It replaces the whole default instruction, including the JSON schema, so it must still ask for a JSON object with `answer` and `confidence`. It is used as given, so start it with a newline (`"\n\n..."`) or it will run into the end of your prompt. `booth.DEFAULT_SUFFIX` shows the default text to copy from.

**Limits.**

- Reasoning replies are longer. If your client caps output tokens, set the limit high enough for the working plus the JSON. A reply cut off before the JSON is a parse failure and spends a retry.
- It is slower: about 1.2 to 1.4 times the plain call's latency on Qwen 7B in two benchmark runs on an Apple M3.
- It did not help trivia or multiple-choice questions in these runs.
- The 92.5% figure above was measured with an equivalent wording before `suffix=` existed. Re-run the benchmark with `REASONING_SUFFIX` to check it on your model.
- On v0.5.9 or earlier there is no `suffix=`. Upgrade, or wrap your `call_fn` and replace BOOTH's closing sentence, which breaks if that wording changes.

**Seen in:** [`examples/Vedantgitbot_latency_accuracy`](examples/Vedantgitbot_latency_accuracy), issues [#32](https://github.com/Vedantgitbot/booth/issues/32) and [#33](https://github.com/Vedantgitbot/booth/issues/33).

---

## 11. A reply is rejected for a repeated key or a non-finite answer

**Symptom.** An attempt fails to parse and `attempt.error` reads `JSON object has duplicate keys: 'confidence'` or `'answer' was a non-finite number (NaN or Infinity)`, although the reply looks like ordinary JSON. With retries left, the model is asked to correct its format.

**Cause.** From v0.6.2, BOOTH no longer guesses in two cases that Python's decoder accepts silently. A top-level object that repeats a key, such as two `confidence` values, contradicts itself, and the decoder's last-value-wins rule would have let the higher one through. A non-finite number as `answer` (`NaN`, `Infinity`, or `1e400`, which Python reads as infinity) used to be turned into the text `"inf"` or `"nan"`. The string `"inf"` is still ordinary text and still valid.

**What to do.** Read `attempt.raw_text` and `attempt.error` to see what the model sent. It is usually a model fault and the retry fixes it. If it keeps happening, check that your prompt or `suffix=` does not contain an example object with a repeated key. Only the top-level object is checked: a repeated key inside a nested value does not trigger it. If a reply holds several objects, the last valid one is used, and a later invalid one does not hide an earlier valid one.

**Seen in:** issue [#56](https://github.com/Vedantgitbot/booth/issues/56).

---

## 12. `check_with_evidence()` raises `TypeError` for a bare string as evidence

**Symptom.** `check_with_evidence()` raises `TypeError: evidence must be an iterable of strings, not str` (or `bytes`, `bytearray`) before `compare_fn` runs.

**Cause.** From v0.6.3, BOOTH rejects a bare `str`, `bytes` or `bytearray` as evidence. A string is itself an iterable of one-character strings, so before this a comparator that looped over `evidence` saw single characters and returned a silently wrong score. An empty string used to return `UNCERTAIN` with `NO_EVIDENCE`; it now raises too.

**What to do.** Wrap a single passage in a list: `evidence=[passage]`. If the evidence comes from a database row or a tool result, turn each field into a readable string first, and include the subject in each string so a comparator can tell what it is about. An empty list or tuple still returns `NO_EVIDENCE`. From v0.6.4, a value that is not a collection at all, such as an `int`, raises `TypeError: evidence must be an iterable of strings, not int` the same way, and `None` still returns `NO_EVIDENCE`.

**Seen in:** issue [#63](https://github.com/Vedantgitbot/booth/issues/63), raised in the comments on the DEV post about NLI comparator scores.

---

## 13. A long reply is rejected for exceeding `max_response_chars`

**Symptom.** An attempt fails to parse and `attempt.error` reads `response exceeded max_response_chars (262144): got <n> characters`. With no retries left the result is `UNCERTAIN` with `method == "parse_failure"`, and `call_failed` is `False`. `attempt.raw_text` ends with `... [truncated: reply was <n> characters]`.

**Cause.** From v0.6.3, a reply longer than `max_response_chars` (262,144 characters by default) is rejected before any parsing. It is usually runaway output, such as a model repeating itself until the token limit.

**What to do.** Check the output-token limit in your own `call_fn`. If very long replies are legitimate, raise the cap, for example `max_response_chars=1_000_000`, or pass `None` to restore the earlier behaviour. The cap limits input size, not parse time (Tutorial §3.10). `attempt.raw_text` holds only a truncated copy of the reply.

**Seen in:** issue [#54](https://github.com/Vedantgitbot/booth/issues/54).

---

## 14. The last valid JSON object wins, including echoed untrusted text

**Symptom.** The answer BOOTH returns is not the object the model produced for itself, but a JSON object that appeared in text the model was given (for example a retrieved passage, a tool result or user input) and repeated in its reply.

**Cause.** With the default parser, the last valid top-level JSON object in the reply is the one used (Tutorial §3.8). If untrusted text contains a valid JSON object and the model echoes it after its own object, the echoed object wins. Parsing alone does not check where the object came from.

**What to do.** When the model can repeat untrusted text, do not rely on parsing alone: use `validator=` to check the answer, or verify it against evidence with `check_with_evidence()`.

**Seen in:** issue [#66](https://github.com/Vedantgitbot/booth/issues/66).

---

## 15. A parse failure says the JSON scan stopped after 256 failed decode attempts

**Symptom.** An attempt fails to parse and `attempt.error` (also `result.detail` on an `UNCERTAIN` result) reads `JSON scan stopped after 256 failed decode attempts`, although the reply seems to contain a JSON object.

**Cause.** From v0.6.4, the default parser stops after 256 failed decode attempts in one reply, so a reply full of broken braces cannot make it spend seconds scanning. A `{` that cannot start an object (one not followed by `"` or `}`) is skipped and does not count, so the attempts that count are objects that start correctly and then fail to decode, such as a long run of truncated objects. When that cap is what stops the scan and no valid object was found before it, this message replaces the generic one. A valid object found before the cap is still used; one that sits after the cap is never reached.

**What to do.** Read `attempt.raw_text` to see what the model sent. It is usually runaway or repeated output, and the retry fixes it. If your replies legitimately carry many broken objects before the real one, extract the object yourself with `parse_fn=`, which replaces the default extraction (Tutorial §3.7).

**Seen in:** issues [#65](https://github.com/Vedantgitbot/booth/issues/65) and [#70](https://github.com/Vedantgitbot/booth/issues/70).

---

## 16. A reply that used to be accepted is now a parse failure, although it contains a valid-looking object

**Symptom.** The reply contains a valid-looking `{"answer": ..., "confidence": ...}` object, but the attempt is a parse failure. The object sits inside a larger object that is itself broken - a trailing comma, Python's `False`, or a reply truncated before the outer closing brace - or after a stray `{"` in prose.

**Cause.** The parser no longer resumes scanning inside an object that failed to decode, because the nested object it found there is not the model's top-level answer (Tutorial §3.8). It skips to the broken object's closing brace, and stops scanning if that object never closes. Earlier versions accepted the nested object, which could return a quoted or source answer instead of the model's own.

**What to do.** Read `attempt.raw_text`; the retry usually fixes the outer object. If your replies legitimately nest the answer inside a wrapper, extract it yourself with `parse_fn=`, which replaces the default extraction (Tutorial §3.7).

**Seen in:** issue [#119](https://github.com/Vedantgitbot/booth/issues/119).
