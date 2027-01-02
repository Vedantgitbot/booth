# BOOTH Tutorial

A practical guide to BOOTH's public API and how each function, type, property, and method works. This version documents `v0.6.4`. The rich comparator (dictionary results, `contradiction_threshold`, and the two new reason codes) `BoothResult.confidence_threshold`, `BoothResult.explain()` and the rejection of text that cannot be encoded as UTF-8 are **Unreleased**: they describe the main branch, not the published `v0.6.4` package.

BOOTH is a lightweight checkpoint layer for LLM outputs. It takes an LLM call, evaluates the returned response for parsing, ambiguity, confidence, and optional application-specific validation, and gives your application a structured `BoothResult`.

This tutorial focuses on **how BOOTH works and how to use its API**. Guidance about when BOOTH is appropriate, when it is unnecessary, and its broader limitations belongs in `USECASES.md`.

---

## 1. Installation

Install BOOTH from PyPI:

```bash
pip install boothpy
```

For local development:

```bash
git clone https://github.com/Vedantgitbot/booth.git
cd booth
pip install -e ".[dev,typecheck]"
```

Check the installed version:

```python
import booth

print(booth.__version__)
```

---

## 2. The BOOTH Model

The normal BOOTH flow looks like this:

```text
Your application
      │
      ▼
 booth.check()
      │
      ▼
   call_fn  ──►  LLM  ──►  response (a string)
      │
      ▼
 parse_fn (optional) or BOOTH's default JSON extraction
      │
      ├── valid format?
      ├── custom validator?
      ├── ambiguous?
      └── confidence >= threshold?
      │
      ▼
  BoothResult
```

The application owns the LLM client. BOOTH does not require a particular provider.

```python
def call_llm(prompt: str) -> str:
    return your_llm_client(prompt)
```

BOOTH calls this function whenever it needs an LLM attempt.

---

# 3. `check()`

`check()` is the primary synchronous BOOTH API.

```python
booth.check(
    call_fn,
    prompt,
    threshold=0.7,
    max_retries=1,
    on_attempt=None,
    *,
    validator=None,
    parse_fn=None,
    suffix=None,
    max_response_chars=262144,
)
```

It runs an LLM call, evaluates the response, optionally retries it, and returns a `BoothResult`.

## Basic example

```python
import booth

def call_llm(prompt: str) -> str:
    return your_llm_client(prompt)

result = booth.check(call_llm, "What is the capital of France?")

if result.ok:
    print(result.answer)
else:
    print(result.status)
```

---

## 3.1 `call_fn`

`call_fn` is the function BOOTH uses to communicate with your LLM.

It receives the generated prompt and must return the model's response as a **string**. If a provider uses a format that BOOTH's default JSON extraction does not understand, keep returning that string from `call_fn` and use `parse_fn` (§3.7) to convert it into a structured dictionary.

```python
def call_llm(prompt: str) -> str:
    response = client.chat.completions.create(...)
    return response.choices[0].message.content
```

It can be any synchronous callable. A callable object is valid:

```python
class MyClient:
    def __call__(self, prompt: str) -> str:
        return self._client.chat.completions.create(...).choices[0].message.content

result = booth.check(MyClient(), "What is the capital of France?")
```

`check()` requires a synchronous callable. An `async def` function, or an object whose `__call__` is `async def`, raises `TypeError` immediately; use `acheck()` for those (§6).

As of `v0.5.2`, a non-callable `call_fn` raises `TypeError` immediately, rather than crashing inside the retry loop:

```python
booth.check("not_callable", "What is the capital of France?")
# TypeError: call_fn must be callable, got str
```

If `call_fn` itself raises while BOOTH is running (a bad API key, a retired model name, a network error), BOOTH does not propagate the exception. It records the error on the attempt, retries if retries remain, and returns a normal `UNCERTAIN` result. Use `result.call_failed` (§17.1) to tell that apart from a model that simply answered badly.

If `call_fn` returns something that is not a string (`None`, a dictionary, a list), that is also a call failure, not a parse failure. If your provider gives you a dictionary, return `json.dumps(d)`, or return the raw string and decode it in `parse_fn`. If `repr()` on the returned value itself raises (for example a broken `__repr__` or an integer beyond Python's decimal display limit), the attempt is still recorded as a call failure and `raw_text` is `<unrepresentable value>`.

---

## 3.2 `prompt`

`prompt` is the question or instruction sent through BOOTH to the model.

```python
result = booth.check(call_llm, "Explain how TCP works.")
```

The prompt can be any application-specific LLM instruction. BOOTH appends its own output instructions to it, asking the model for a JSON object with `ambiguous`, `interpretations`, `chosen_interpretation`, `answer`, and `confidence`. Those instructions are the **suffix** (§3.9): the default one unless you pass `suffix=`. How BOOTH finds the JSON object in the reply is described in §3.8.

Trailing whitespace in your prompt is trimmed before the suffix is added, so `"What is 2+2?"` and `"What is 2+2?\n\n"` send the model exactly the same text. Leading whitespace is kept. The retry prompts trim the same way.

On reasoning-heavy tasks the default "JSON only" instruction can cost accuracy with small models. Reasoning mode (§3.9) and TROUBLESHOOTING entry 10 cover that.

As of `v0.5.2`, a non-`str` `prompt` raises `TypeError` immediately:

```python
booth.check(call_llm, 123)
# TypeError: prompt must be a str, got int
```

---

## 3.3 `threshold`

`threshold` controls the minimum confidence required for an otherwise acceptable answer.

```python
result = booth.check(call_llm, "What is 2 + 2?", threshold=0.8)
```

The default is `booth.DEFAULT_THRESHOLD`, currently `0.7`. A `bool` or non-number raises `TypeError`, and a value outside `[0.0, 1.0]` raises `ValueError`. Confidence exactly equal to the threshold passes (the comparison is `>=`).

The confidence value is **reported by the model itself**. BOOTH does not independently calibrate or verify that probability.

---

## 3.4 `max_retries`

`max_retries` specifies how many additional attempts BOOTH may make after the initial attempt.

```python
booth.check(call_llm, prompt, max_retries=2)
```

```text
max_retries=0  → 1 total attempt
max_retries=1  → up to 2 total attempts
max_retries=2  → up to 3 total attempts
```

The default is `booth.DEFAULT_MAX_RETRIES` (`1`).

`max_retries` must be an `int`. A non-integer such as `1.5` raises `TypeError` immediately, and a negative value raises `ValueError`. (`True`/`False` are accepted and mean 1 and 0.)

The retry prompt depends on what went wrong:

```text
Low confidence
    → ask the model to reconsider

Parse failure
    → ask the model to correct its response format

Validator failure
    → show the validation failure and ask for a correction

Call failure (call_fn raised or returned a non-string)
    → ask again with the original prompt
```

As of `v0.5.4`, a failed call is retried with the original prompt, exactly as in the first attempt.

Every retry prompt ends with the same suffix as the first call (§3.9). Since `v0.6.0` that includes a suffix you supplied yourself.

Ambiguity is different: an ambiguous attempt is returned immediately rather than retried.

---

## 3.5 `on_attempt`

`on_attempt` is an optional callback executed after each attempt.

```python
def log_attempt(index, attempt):
    print("Attempt:", index)
    print("Confidence:", attempt.confidence)
    print("Parsed:", attempt.parse_ok)
    print("Ambiguous:", attempt.ambiguous)
    print("Validation:", attempt.passed_validation)

result = booth.check(call_llm, "What is the capital of France?", on_attempt=log_attempt)
```

The callback receives `index` (the attempt number, starting at 0) and `attempt` (an `Attempt` object, §13).

For `check()`, `on_attempt` must be synchronous, and it must not raise: if `on_attempt` itself raises, that exception propagates and aborts `check()`, even though the model call for that attempt has already been made, so the attempt's result is lost. Catch and handle the callback's own errors (for example, logging failures) inside the callback. Passing an asynchronous callback raises `TypeError`. This applies to a plain `async def` function and to an object whose `__call__` is `async def`.

As of `v0.5.3`, a non-callable `on_attempt` raises `TypeError` immediately in both `check()` and `acheck()`, before any LLM call is made:

```python
booth.check(call_llm, "What is the capital of France?", on_attempt="not_callable")
# TypeError: on_attempt must be callable, got str
```

---

## 3.6 `validator`

`validator` is an optional application-defined validation function.

It is useful when an answer must satisfy a rule that BOOTH's normal ambiguity and confidence checks cannot express.

```python
def is_valid_order_id(answer: str) -> bool:
    return answer.strip().upper().startswith("ORD-")

result = booth.check(call_llm, "What is the order ID?", validator=is_valid_order_id)
```

The validator receives the answer text.

As of `v0.5.5`, a non-callable validator raises `TypeError` immediately, before any LLM call is made. Passing `validator=is_valid(answer)` instead of the function itself is rejected upfront:

```python
booth.check(call_llm, "What is the order ID?", validator="not_callable")
# TypeError: validator must be callable, got str
```

### Boolean return

The simplest validator returns a boolean. `True` means validation passed and `False` means it failed. If retries remain, BOOTH tells the model that validation failed and asks it to correct the answer.

```python
def validate(answer: str) -> bool:
    return answer.isdigit()
```

### Returning a reason

A validator can also return `(bool, str)`:

```python
def validate_amount(answer: str):
    if not answer.replace(".", "", 1).isdigit():
        return False, "The answer must be a numeric amount, e.g. 42.50"
    return True, ""
```

The reason is included in the retry prompt, which gives the model a specific correction signal.

### `None` as the reason

A validator may return `(True, None)` or `(False, None)`. When validation fails and the reason is `None`, BOOTH uses a generic failure message.

### Lists are also accepted

```python
return [False, "must be numeric"]
```

The supported return forms are `True`, `False`, `(True, "reason")`, `(False, "reason")`, `(True, None)`, `(False, None)`, and the same six as two-element lists. Numpy booleans are treated like native booleans. Anything else is a failed validation.

### Evaluation order

For every attempt, BOOTH works in this order:

```text
1. Parsing      (default extraction, or parse_fn)
2. Validator    (runs on every attempt that parsed, ambiguous or not;
                 the outcome is recorded on the attempt)
3. Ambiguity    (an ambiguous attempt is returned immediately as AMBIGUOUS,
                 whatever validation said)
4. Validation   (a failed validation means retry, not accept)
5. Confidence
```

Validation therefore occurs **before confidence**. A highly confident answer can still fail the validator and be retried. The validator does not run on an attempt that failed to parse.

> **Changed in `v0.6.0`:** the validator now also runs on ambiguous attempts. Before, an ambiguous attempt skipped it and `passed_validation` stayed `True`, so an unvalidated answer looked validated. Now `attempt.passed_validation` and `attempt.validation_error` describe the ambiguous answer truthfully. The status is still `AMBIGUOUS` and `ok` is still `False`, a failed validation on an ambiguous attempt does not trigger a retry, and `result.method` stays `"ambiguity"`.
>
> Two consequences: a validator you wrote for `0.5.x` may now be called with an ambiguous attempt's answer, and that answer can be an empty string, because a blank `answer` is allowed when the model marks the question ambiguous.

### Validator exceptions

If the validator raises an exception, BOOTH treats validation as failed rather than crashing the whole check.

```python
def broken_validator(answer):
    raise RuntimeError("oops")

result = booth.check(call_llm, prompt, validator=broken_validator, max_retries=0)
```

The result becomes `UNCERTAIN`, and the attempt records the validation error.

### Validators are synchronous

Validators must be synchronous in both `check()` and `acheck()`. Since `v0.6.2`, an `async def` validator raises `TypeError` immediately, before any LLM call, the same way a non-callable one does. Before, it was only caught after the model had answered, and the failure went into the retry prompt as if the model had caused it.

A synchronous function that returns a coroutine, such as a lambda wrapping an async function, passes that check because BOOTH cannot see inside it. BOOTH catches it at run time and records a failed validation. If your validation needs asynchronous work, resolve that work before calling BOOTH.

---

## 3.7 `parse_fn`

`parse_fn` is an optional, synchronous parser added in `v0.5.7` for providers that return a string in a format the default JSON extraction should not interpret.

```python
parse_fn(raw: str) -> Optional[dict]
```

It receives the raw string returned by `call_fn` and must return the structured dictionary that BOOTH normally extracts, or `None` when parsing fails.

```python
from typing import Optional

def parse_provider_response(raw: str) -> Optional[dict]:
    provider_response = provider_decode(raw)
    return {
        "answer": provider_response.answer,
        "confidence": provider_response.confidence,
    }

result = booth.check(
    call_llm,
    "What is the capital of France?",
    parse_fn=parse_provider_response,
)
```

### What changes and what does not

- **Replaces extraction.** When `parse_fn` is supplied it fully replaces BOOTH's default JSON extraction (§3.8). It is not layered on top of it.
- **Same validation.** The returned dictionary follows the rules of a normally parsed response. `answer` and `confidence` are required, `confidence` must be a number in `[0.0, 1.0]` (a boolean is rejected), a `dict` or `list` `answer` is rejected, an empty `answer` is rejected unless the attempt is ambiguous, and `ambiguous` is coerced from a boolean or `"true"`/`"false"`. Extra fields stay available in `result.parsed`.
- **Same pipeline.** The result feeds the existing validator, retry, confidence, ambiguity, and `BoothResult` handling.
- **The prompt is unchanged.** BOOTH still appends its output instructions to your prompt (the default JSON ones, unless you pass `suffix=`, §3.9). `parse_fn` changes parsing only.
- **Parse failures, not call failures.** A parser exception, a `None` result, a non-dict result, or a dictionary that fails validation is reported as a parse failure, and `call_failed` stays `False`. Since `v0.6.3`, a `parse_fn` that returns a coroutine (a synchronous wrapper around an async function, say) is a parse failure too: BOOTH closes the coroutine and records `parse_fn must be synchronous and return a dict, not a coroutine`.
- **Error messages.** The attempt's `error` reads `parse_fn raised <ExceptionType>: <message>` for an exception, or `parsed response was <type>, expected dict` for a non-dict result.
- **Retry prompts still talk about JSON.** A failed `parse_fn` result gets the parse-failure retry prompt, whose first sentence refers to "a valid JSON object with the required keys". If that does not suit your provider-native format, use `max_retries=0` and retry in your own code.
- **No `pre_json_text`.** `attempt.pre_json_text` (§13) is `None` when `parse_fn` is used, because BOOTH did not choose a JSON object.
- **`call_fn` still returns a string.** A non-`str` return is a call failure and never reaches `parse_fn`.

### Validation

`parse_fn` must be callable and synchronous. In both `check()` and `acheck()`, a non-callable or `async def` `parse_fn` raises `TypeError` immediately, before any LLM call:

```python
booth.check(call_llm, "q", parse_fn="not-callable")
# TypeError: parse_fn must be callable, got str
```

Resolve asynchronous provider decoding before calling BOOTH.

`parse_fn=None` (the default) is a true no-op, and `parse_fn` is not used by `check_with_evidence()`.

---

## 3.8 How the default parser picks the JSON object

When no `parse_fn` is given, BOOTH looks for the JSON object in the model's reply with these rules (`v0.5.9`):

- **The object can be anywhere.** Prose, reasoning, or code fences before or after it are fine.
- **Only top-level objects are candidates.** An object nested inside another object (for example under a `"meta"` key) is never used on its own.
- **The last valid top-level object wins.** That includes an object the model merely repeats: if untrusted text contains a valid JSON object and the model echoes it after its own object, the echoed object is the one used. When the model can repeat untrusted text, do not rely on parsing alone: use `validator=` to check the answer, or verify it with `check_with_evidence()`. If the reply holds a draft object followed by a final one, the final one is used. A later object that is invalid (missing `answer`, bad `confidence`) does not hide an earlier valid one.
- **The outer object decides.** If the only top-level object is invalid, for example its `answer` is a dict, the attempt is a parse failure and the retry prompt fires. A valid-looking object nested inside it does not rescue it.
- **Braces in text are harmless.** Text such as `\frac{1}{2}` or `{x}` is not a JSON object and is skipped, and braces inside a JSON string value are ordinary content.
- **Failures name the last object.** When several objects are invalid, `attempt.error` describes the last one in the reply.
- **Very deep nesting is a parse failure.** The guard also counts unclosed `{` and `[` characters outside strings, not only genuinely nested objects: more than 1,024 of them before a valid object (for example about 1,500 stray `{`) is a parse failure ("JSON nesting exceeds the safe parser limit"), while about 500 stray `{` is fine. JSON nested deeper than 1024 levels is rejected (since `v0.5.8`).
- **A repeated key is a parse failure.** Since `v0.6.2`, a top-level object that repeats a key (two `confidence` values, say) is rejected with the error `JSON object has duplicate keys: 'confidence'`, instead of silently using the last value. Only the top-level object is checked. A repeated key inside a nested value or a string does not trigger it, and `.parsed` is still a plain dict. A later valid object is still preferred to an earlier one, and an earlier valid object can still be used if the last one is rejected.
- **A non-finite `answer` is a parse failure.** Since `v0.6.2`, an `answer` of `NaN`, `Infinity`, `-Infinity`, or a number too large for a float (`1e400`) is rejected, instead of being turned into the text `"inf"` or `"nan"`. The string `"inf"` is still ordinary text. A non-finite `confidence` has always been rejected.
- **Text that cannot be encoded as UTF-8 is a parse failure (Unreleased).** A lone surrogate such as `\ud800` in `answer`, `interpretations` or `chosen_interpretation` rejects the object.
- **The text before the chosen object is kept.** Since `v0.6.0` it is available as `attempt.pre_json_text` (§13).
- **Stray braces are skipped.** Since `v0.6.4`, a `{` that is not followed by `"` or `}` (after JSON whitespace) cannot start an object, so the parser skips it without a decode attempt. A long run of `{` inside an unterminated string used to cost one failed decode per brace and took seconds; it now costs one.
- **A stopped scan says so.** Since `v0.6.4`, the parser stops after 256 failed decode attempts in one reply. When that cap is what stops the scan and no valid object was found before it, `attempt.error` reads `JSON scan stopped after 256 failed decode attempts` instead of the generic no-candidate message. A valid object found before the cap is still used, and a valid object that sits after the cap is never reached.

Before `v0.5.9` the first valid object was used, and a nested object could be picked instead of its invalid parent.

```text
Let me work it out: 12 * 4 = 48, half is 24.
{"ambiguous": false, "interpretations": [], "chosen_interpretation": null,
 "answer": "24", "confidence": 0.95}
```

BOOTH uses the object on the last two lines and ignores the working above it. With this reply, `attempt.pre_json_text` is `"Let me work it out: 12 * 4 = 48, half is 24."`.

---

## 3.9 `suffix=` and the prompt templates

*Added in `v0.6.0`.*

BOOTH adds output instructions to the end of your prompt: the JSON schema, what `ambiguous` and `confidence` mean, and a line telling the model what to output. That text is the **suffix**. By default it is `booth.DEFAULT_SUFFIX`, exactly the wording BOOTH has always used.

`suffix=` replaces it. It is keyword-only and optional, and it is available on both `check()` and `acheck()`:

```python
result = booth.check(call_llm, prompt, suffix=booth.REASONING_SUFFIX)
```

Leaving it out, or passing `None`, keeps the default. Nothing about the default prompt changed in `v0.6.0`.

### The two templates

| Template | What it asks the model to do |
| --- | --- |
| `booth.DEFAULT_SUFFIX` | Output the JSON object and nothing else. Byte-identical to the text used since `v0.1`. |
| `booth.REASONING_SUFFIX` | Work the question out first if it needs it, then end the reply with the same JSON object. Same schema and same guidance as the default. |

Both are plain strings you can read, print, and build on.

### Reasoning mode

The default suffix says "Output ONLY the JSON object, nothing else". That leaves a small model no room to think, and on reasoning-heavy questions it can cost accuracy. `REASONING_SUFFIX` lets the model reason first. The default parser (§3.8) uses the last valid top-level object, so the working text before the JSON is ignored for the answer and kept in `attempt.pre_json_text`:

```python
result = booth.check(call_llm, "A train leaves at 3:40 and the trip takes 95 minutes. When does it arrive?",
                     suffix=booth.REASONING_SUFFIX)

attempt = result.attempts[-1]
print(result.answer)             # "5:15"
print(attempt.pre_json_text)     # the model's working, for logs and debugging
```

Things to know before using it:

- **Replies get longer.** Set a generous output-token limit in your own `call_fn`. If the limit cuts the reply off before the JSON object, the attempt is a parse failure.
- **It is slower.** In the benchmark example, the reasoning arm took about 1.8 times as long as the default prompt on one model.
- **It helps only some tasks.** On a 7B model, GSM8K accuracy was 97.5% with a plain call, 35.0% with the default prompt, and 92.5% with room to reason. It did not help trivia or TruthfulQA-style questions, and on a second model the default prompt did not show the same drop. It is an option to try on reasoning-heavy tasks, not a general upgrade. See TROUBLESHOOTING entry 10.

### Adding a format line to the default

Extend the default instead of replacing it when you only need to say more about the answer. The schema stays intact and the extra line reaches every attempt and every retry:

```python
FORMAT_LINE = (
    '\n\nPut the answer in the "answer" field as one quantity with its unit, '
    "for example 12.34 USD, rounded the way the question says."
)

result = booth.check(
    call_llm,
    prompt,
    suffix=booth.DEFAULT_SUFFIX + FORMAT_LINE,
    validator=is_valid_amount,
)
```

This pairs well with a validator. A validator can only check what the model was told to produce, so telling it the format in the suffix, on every attempt, is what lets the validator reject a bad answer and have the retry fix it.

### Rules

- **Type and content.** `suffix` must be a `str` that is not empty or whitespace-only. A non-`str` raises `TypeError` and a blank one raises `ValueError`, both before any LLM call.
- **Appended as written.** BOOTH trims trailing whitespace from your prompt and appends the suffix exactly as given. BOOTH does not add a separator, so start your suffix with a blank line (`"\n\n"`), as the two templates do. Otherwise it runs straight into the prompt.
- **Keep the schema.** The default parser looks for a JSON object with `answer` and `confidence`. A suffix that does not ask for one makes every attempt a parse failure. The easiest way to stay safe is to start from `DEFAULT_SUFFIX` or `REASONING_SUFFIX`. If you replace the instructions with your own format and a matching `parse_fn` (§3.7), set `max_retries=0` or retry in your own code, because the parse-failure retry still refers to a JSON object.
- **The same suffix on every attempt.** The first call, the low-confidence retry, the validation-failure retry, the parse-failure retry, and the re-ask after a failed call all end with your suffix.
- **The parse-failure retry follows the suffix.** With the default suffix, that retry keeps its usual wording ("…and nothing else, no markdown code fences, no commentary before or after it"). With any other suffix, that line is replaced by "Follow the output format below exactly, and make sure your reply ends with the single JSON object", because a custom suffix may allow working before the JSON.
- **`check()` and `acheck()` behave identically.**

### Not changed by `suffix=`

`suffix=` changes what BOOTH asks for. It does not change how replies are judged: parsing (§3.8), the validator (§3.6), ambiguity (§4), and the confidence threshold work the same way. `check_with_evidence()` makes no LLM call and has no suffix.

---

## 3.10 `max_response_chars`

*Added in `v0.6.3`.*

`max_response_chars` caps the length of the string `call_fn` returns, before any parsing. It is keyword-only and available on both `check()` and `acheck()`:

```python
result = booth.check(call_llm, prompt, max_response_chars=131_072)
```

The default is `booth.DEFAULT_MAX_RESPONSE_CHARS` (262,144 characters, about 256 KiB of ASCII). Pass `None` to disable the cap and keep the previous behaviour.

### What happens over the limit

An oversized reply is a normal parse failure for that attempt, not an exception:

- `attempt.parse_ok` is `False`, `attempt.call_failed` stays `False`, and `attempt.error` reads `response exceeded max_response_chars (<limit>): got <n> characters`.
- Normal retry handling applies. With retries left, the parse-failure retry prompt is used; it does not repeat the oversized reply. With none left, the result is `UNCERTAIN` and `result.method` is `"parse_failure"`.
- The check runs before the default parser and before `parse_fn`, so neither ever sees an oversized reply.
- `attempt.raw_text` keeps at most `max_response_chars` characters plus a `... [truncated: reply was <n> characters]` marker, so the guard does not store the full reply on the result or in `to_dict()`. If the reply is only just over the limit, the full reply is kept, because truncating would not make the stored copy shorter.

### Why a cap

BOOTH already rejects JSON nested deeper than 1024 levels, but a very large reply still costs time in the JSON scan and memory in `Attempt.raw_text`. On one machine, parsing a 4 MiB reply took about 108 ms for a single huge string field, 130 ms for a long reasoning trace followed by JSON, and 2.2 s for 1,000 unclosed openers near the depth limit. At the 262,144-character default, those same inputs took about 7 ms, 8 ms and 190 ms.

The cap bounds the **input size, not the parse time**. Before `v0.6.4`, another pathological 262 KiB reply, made of repeated 1,000-deep failed objects, took about 2.4 s, because the parser tried a decode at every `{`. Since `v0.6.4` the parser skips a `{` that cannot start an object and stops after 256 failed decodes (§3.8): that shape now takes about 17 ms and the unclosed-openers shape about 60 ms at the 262,144-character default (the probe's figures, Python 3.12). The cap is still a ceiling on how much text one reply can make BOOTH examine, not a latency guarantee: a reply built so that every one of the 256 allowed decodes reads to the end of the text can still take a second or two at the default limit. `examples/Ronak-jain-afk_parse_size/run_example.py` defines these shapes and prints the timing table so the numbers can be reproduced.

Normal replies are far below the cap; it is aimed at pathological or runaway output.

### Validation

`max_response_chars` must be an `int` greater than or equal to 1, or `None`. A bool, float or string raises `TypeError`; `0` or a negative value raises `ValueError`. Validation happens before any LLM call.

---

# 4. Ambiguity

BOOTH can detect when a question has multiple possible interpretations.

```python
result = booth.check(call_llm, "What is the capital of Georgia?")
```

"Georgia" could refer to the country or the US state. An ambiguous response has:

```python
result.status == booth.AMBIGUOUS
```

The interpretations are available through `result.interpretations`:

```python
if result.status == booth.AMBIGUOUS:
    print(result.interpretations)
```

Ambiguous attempts are not automatically retried, because reconsidering the same question does not necessarily resolve the ambiguity in the question itself. Since `v0.6.0`, a validator you supplied does run on an ambiguous attempt's answer (§3.6), so the attempt records whether it passed. A failed validation does not cause a retry and does not change the status.

Ambiguity detection depends on the model noticing the ambiguity. Some models pick one interpretation without flagging it.

## 4.1 Using an ambiguous result

An `AMBIGUOUS` result is rejected (`ok` is `False`), but it carries more than a status. The model still answered under its best-guess reading, and BOOTH keeps all of it:

| Where | What it holds |
| --- | --- |
| `result.answer` | The answer under the interpretation the model chose |
| `result.interpretations` | The readings the model listed |
| `result.attempts[-1].chosen_interpretation` | Which reading it answered under |
| `result.confidence` | The model's own confidence in that answer |
| `result.attempts[-1].passed_validation` | Whether your validator accepted the answer (§3.6) |

A common use is to show the user the readings and the answer you would give, and let them choose:

```python
result = booth.check(call_llm, "What is the capital of Georgia?", validator=my_validator)

if result.status == booth.AMBIGUOUS:
    attempt = result.attempts[-1]
    message = (
        f"This question has more than one reading: {result.interpretations}. "
        f"Answering as '{attempt.chosen_interpretation}': {result.answer}"
    )
    if not attempt.passed_validation:
        message += " (this answer failed validation)"
    show_to_user(message)
```

Two cautions:

- **Confidence is the model's own estimate.** It does not make an ambiguous answer safe or correct, and in several experiments it did not separate right answers from wrong ones. Treat it as information to show or log, not as a reason to trust the answer.
- **`ok` stays `False`.** Code that checks `result.ok`, or calls `unwrap()`, will not accept an ambiguous answer by accident. If you decide to use `result.answer` anyway, that decision belongs in your application.

---

# 5. Confidence and Retries

For a non-ambiguous, successfully parsed response that passes the validator, BOOTH checks the model's reported confidence.

```python
result = booth.check(call_llm, "What is the capital of France?", threshold=0.8, max_retries=1)
```

If the first attempt has sufficient confidence, `result.status == booth.ACCEPTED`. If the first attempt fails but a retry produces an acceptable answer, `result.status == booth.REPAIRED`.

```text
Attempt 1: confidence 0.55
        │
        ▼
below threshold → retry
        │
        ▼
Attempt 2: confidence 0.91
        │
        ▼
REPAIRED
```

---

# 6. `acheck()`

`acheck()` is the asynchronous equivalent of `check()`. It accepts the same arguments, including `parse_fn` (§3.7) and `suffix` (§3.9); its async `call_fn` must still return a string.

```python
result = await booth.acheck(call_fn, prompt)
```

```python
import booth

async def call_llm(prompt: str) -> str:
    return await async_client(prompt)

async def ask(prompt: str):
    result = await booth.acheck(call_llm, prompt, threshold=0.7, max_retries=1)
    if result.ok:
        return result.answer
    return "Unable to provide an acceptable answer."
```

The behavior is otherwise the same as `check()`, including the argument validation described in §3. A non-`str` `prompt`, a non-callable `call_fn`, a non-callable `on_attempt`, a non-callable `validator`, a non-callable or `async def` `parse_fn`, and a non-`str` or blank `suffix` all raise immediately, before any LLM call.

---

## 6.1 Async `call_fn`

`acheck()` requires an asynchronous callable.

```python
async def call_llm(prompt: str) -> str:
    return await async_client(prompt)
```

A `functools.partial` wrapping an async function works:

```python
import functools

async def call_llm(prompt: str, system: str = "") -> str:
    ...

wrapped = functools.partial(call_llm, system="be concise")
result = await booth.acheck(wrapped, "What is the capital of France?")
```

An object whose `__call__` is `async def` works:

```python
class MyAsyncClient:
    async def __call__(self, prompt: str) -> str:
        return await self._client.chat.completions.create(...)

result = await booth.acheck(MyAsyncClient(), "What is the capital of France?")
```

A synchronous callable whose `__call__` happens to return an awaitable is intentionally not treated as async. Use a real `async def`.

Passing a synchronous `call_fn` to `acheck()` raises `TypeError`, and passing an async one to `check()` does as well, rather than returning an unawaited coroutine.

A synchronous wrapper around an async function (such as `lambda prompt: async_client(prompt)`) passes that upfront check and returns a coroutine at run time. BOOTH closes the coroutine and records a failed attempt with `call_fn returned coroutine, expected str` (`call_failed=True`, `parse_failure`) instead of leaking an unawaited-coroutine warning.

---

## 6.2 Async `on_attempt`

With `acheck()`, `on_attempt` may be synchronous or asynchronous.

```python
async def log_attempt(index, attempt):
    await save_attempt(index, attempt)

class AsyncLogger:
    async def __call__(self, index, attempt):
        await self._flush_to_queue(index, attempt)

result = await booth.acheck(call_llm, "What is the capital of France?", on_attempt=AsyncLogger())
```

BOOTH awaits recognized asynchronous callbacks.

A callback that returns a coroutine instead of doing its work — a sync wrapper around an async callback, or an async callback that returns an inner coroutine — has that coroutine closed and raises `TypeError`. Pass a sync callback, or use an `async def` callback with `acheck()` that awaits its work directly. Like any other callback error, this `TypeError` propagates and aborts the run after that attempt's model call.

As with `check()` (§3.5), `on_attempt` must not raise: if it does (or an asynchronous callback fails when awaited), that exception propagates and aborts `acheck()`, even though the model call for that attempt has already been made, so the attempt's result is lost. Catch and handle the callback's own errors inside the callback.

---

# 7. `check_with_evidence()`

`check_with_evidence()` is BOOTH's evidence-agreement checkpoint. The signature below includes the unreleased `contradiction_threshold` keyword; omit it when using `v0.6.4`.

```python
booth.check_with_evidence(
    answer,
    evidence,
    compare_fn,
    evidence_threshold=DEFAULT_THRESHOLD,
    *,
    comparator=None,
    evidence_ids=None,
    contradiction_threshold=0.7,
)
```

Unlike `check()`, this function does not make an LLM call. Your application supplies the answer, the evidence, and a comparison function.

```python
result = booth.check_with_evidence(
    answer="Paris is the capital of France.",
    evidence=["France's capital city is Paris."],
    compare_fn=compare_answer_to_evidence,
)
```

As of `v0.5.1`, every non-`ACCEPTED` result also carries a specific `reason` code and a human-readable `detail` string (§7.8). `check()` and `acheck()` results always have `reason` set to `None`, since the reason codes belong to `check_with_evidence()`; an `UNCERTAIN` result from `check()` or `acheck()` carries the final attempt's failure in `detail` instead (the parse or call error, the validator's message, or the confidence that fell below the threshold), so there is no need to inspect `result.attempts[-1]` to find out why.

---

## 7.1 `answer`

`answer` is the answer that you want to compare against the supplied evidence.

An empty, whitespace-only, or `None` answer is treated as missing. BOOTH returns:

```python
result.status == booth.UNCERTAIN
result.reason == booth.EMPTY_ANSWER
result.answer is None
result.detail == "answer was empty or whitespace-only"
```

and does not call `compare_fn`. (As of `v0.5.2`, `.answer` is `None` for the whitespace-only case as well as the empty-string case.)

Any other non-`str` value (an `int`, a `list`) is a caller mistake and raises `TypeError` immediately:

```python
booth.check_with_evidence(answer=123, evidence=["e"], compare_fn=my_compare_fn)
# TypeError: answer must be a str, got int
```

---

## 7.2 `evidence`

`evidence` is the evidence your application has already retrieved.

```python
evidence = [
    "Either party may terminate this Agreement upon ninety (90) days written notice."
]
```

BOOTH does not retrieve the evidence itself and does not determine whether it is correct.

An empty evidence sequence is rejected with `status == UNCERTAIN` and `reason == NO_EVIDENCE`.

Pass the evidence as a list (or another collection) of strings. Only the outer type is checked: the elements themselves are not type-checked, so a list such as `[1, None, {...}]` is passed to `compare_fn` exactly as given, and handling non-string elements is `compare_fn`'s responsibility. Since `v0.6.3`, a bare `str`, `bytes` or `bytearray` raises `TypeError` immediately, before `compare_fn` runs, because a comparator that loops over it would see single characters, not passages:

```python
booth.check_with_evidence("45 days", "Refunds within 45 days.", compare_fn)
# TypeError: evidence must be an iterable of strings, not str. Did you mean to wrap individual strings in a list or tuple?

booth.check_with_evidence("45 days", ["Refunds within 45 days."], compare_fn)   # fine
```

An empty string is a bare string too, so it raises; before `v0.6.3` it returned `UNCERTAIN` with `NO_EVIDENCE`. An empty list or tuple still returns `NO_EVIDENCE`. The check runs after the `answer` type check and before the empty-answer check, so it also raises when `answer` is empty.

Since `v0.6.4`, an `evidence` that is neither a collection nor an iterable, such as an `int`, raises `TypeError: evidence must be an iterable of strings, not int` before `compare_fn` runs, instead of failing with a raw `object of type 'int' has no len()`. `None` still returns `NO_EVIDENCE`. The empty-answer path does not raise for it: there a non-collection counts as length 0 when `evidence_ids` is checked, so `check_with_evidence("", 123, fn, evidence_ids=["d1"])` raises the `evidence_ids` length `ValueError`.

As of `v0.5.5`, one-shot iterables (generators, iterators, `map`, `filter`) are accepted. BOOTH converts them to a list once, before the empty check, and `compare_fn` receives that list. As of `v0.5.6`, the type hint for `evidence` is `Iterable[str]`.

Anything with a length (a list, tuple, set, or numpy array) is passed to `compare_fn` as the same object. An exception raised inside your own generator while it is being converted propagates to the caller; it is not reported as `COMPARE_FAILED`.

---

## 7.3 `compare_fn`

`compare_fn` decides whether the answer agrees with the evidence.

```python
def compare_answer_to_evidence(answer, evidence):
    ...
```

It receives `answer` and `evidence`. The comparison logic belongs to your application. For example, a deliberately simple comparator:

```python
def compare_answer_to_evidence(answer, evidence):
    return "90" in answer
```

A real application would normally use a more appropriate comparison method.

`compare_fn` must be synchronous. An `async def compare_fn`, or a synchronous function that returns an un-awaited coroutine, is rejected with `TypeError` (as of `v0.4.9`). If your comparison needs to await something, resolve it before calling `check_with_evidence()`.

**Unreleased:** it may return a rich dictionary instead of a boolean or float:

```python
def compare_answer_to_evidence(answer, evidence):
    # The comparator evaluates all passages and returns its strongest
    # contradiction, rather than averaging it away.
    return {"support": 0.91, "contradiction": 0.08, "neutral": 0.01}
```

The required keys are `support` and `contradiction`; `neutral` is optional. Every required score (and `neutral`, if supplied) must be convertible to a finite float in `[0.0, 1.0]`; boolean scores are not accepted. A missing required score, boolean score, non-finite score, or out-of-range score returns `UNCERTAIN` with `reason == INVALID_SCORE`. BOOTH does not aggregate passage-level scores: the comparator must return the strongest contradiction across passages itself.

If `compare_fn` raises any other exception, BOOTH does not propagate it:

```python
result.status == booth.UNCERTAIN
result.reason == booth.COMPARE_FAILED
result.checker_failed is True
```

`result.detail` contains the exception type and a message truncated to 200 characters. See §7.8. If the message itself cannot be printed, `<unrepresentable value>` is used (Unreleased).

---

## 7.4 Boolean comparison

`compare_fn` may return a boolean. `True` produces `ACCEPTED`. `False` produces:

```python
result.status == booth.BLOCKED
result.reason == booth.EVIDENCE_DISAGREES
result.detail == "compare_fn returned False"
```

Boolean results are strict pass/fail. When `compare_fn` returns `True`, `result.confidence` is `1.0`; that only means "the comparator said yes", not a calibrated confidence score, so do not read it as certainty or compare it with model-reported confidence values. This includes `numpy.bool_`. `evidence_threshold` is not applied to boolean results, which is why the `detail` for a boolean `False` does not mention a threshold (as of `v0.5.2`).

---

## 7.5 Score comparison

`compare_fn` can instead return a score between `0.0` and `1.0`.

```python
def compare_answer_to_evidence(answer, evidence):
    return 0.87

result = booth.check_with_evidence(
    answer, evidence, compare_answer_to_evidence, evidence_threshold=0.8
)
# 0.87 >= 0.8  →  ACCEPTED
```

A score below the threshold produces `BLOCKED` with `reason == EVIDENCE_DISAGREES` and a `detail` such as `"score 0.62 below evidence_threshold 0.8"`.

For a dictionary result, `evidence_threshold` applies to `support`, and the keyword-only `contradiction_threshold` (default `0.7`) applies independently to `contradiction`. BOOTH checks contradiction first: if it reaches its threshold, the result is `BLOCKED` with `reason == EVIDENCE_CONTRADICTS`, even when support is also high. Otherwise, sufficient support gives `ACCEPTED`; insufficient support gives `UNCERTAIN` with `reason == INSUFFICIENT_SUPPORT`. Neutral never causes acceptance. Thus with the default thresholds, all-neutral evidence is `UNCERTAIN`, not `BLOCKED`.

`contradiction_threshold` must be a real number in `[0.0, 1.0]`; a boolean or non-number raises `TypeError`, and an out-of-range value raises `ValueError`.

A value that can be converted to a float, such as the string `"0.8"`, is accepted as a score. A return value that cannot be used as a score (non-numeric, or numeric but outside `[0.0, 1.0]`) is a different failure from a genuine disagreement:

```python
result.status == booth.UNCERTAIN
result.reason == booth.INVALID_SCORE
result.checker_failed is True
```

`evidence_threshold` must be a real number. A `str`, `None`, or `bool` raises `TypeError` immediately, and a value outside `[0.0, 1.0]` raises `ValueError`. `bool` is rejected deliberately: a threshold silently becoming "require a perfect score" or "accept anything" is far more likely to be a mistake than a choice.

```python
booth.check_with_evidence(answer, evidence, compare_fn, evidence_threshold="0.8")
# TypeError: evidence_threshold must be a real number, got str
```

---

## 7.6 Evidence result

The comparison score or boolean result is available through `result.evidence_agreement`. For a rich dictionary result, this field and `confidence` contain the support score, while `result.evidence_contradiction` contains the contradiction score and `result.contradiction_threshold` records the threshold applied. A boolean `True` is `1.0` and a boolean `False` is `0.0`. For `check()` and `acheck()` results these evidence fields are `None`.

To record audit metadata on each `check_with_evidence()` result, pass optional keyword-only `comparator=` (must be a `str` or `None`; defaults to `compare_fn.__name__`, which records `"<lambda>"` for a lambda and `None` for a `functools.partial` or callable object — pass `comparator=` explicitly for a readable name) and `evidence_ids=` (must be a sequence of `str` matching the materialized `evidence` length, checked consistently including on the `EMPTY_ANSWER` path; bare `str`/`bytes`/`bytearray` raise `TypeError`). `BoothResult` and `to_dict()` include `comparator`, `evidence_threshold` (the applied threshold for numeric scores, `None` for booleans and error paths), `evidence_ids`, and `evidence_count`.

---

## 7.7 What `check_with_evidence()` does not do

```text
does not make LLM calls
does not make network calls
does not retrieve evidence
does not retry
does not use a validator
does not use parse_fn
does not use suffix
does not produce parsed LLM JSON
```

It is an evidence comparison gate.

---

## 7.8 `reason`, `detail`, and `checker_failed`

Before `v0.5.1`, `check_with_evidence()` returned `UNCERTAIN` for four unrelated causes with no way to tell them apart. `reason` fixes that.

`reason` is one of seven fixed string codes, set only by `check_with_evidence()`. The last two codes below are Unreleased:

| Code | Status | Meaning | `checker_failed` |
| --- | --- | --- | --- |
| `EMPTY_ANSWER` | `UNCERTAIN` | `answer` was empty, whitespace-only, or `None` | `False` |
| `NO_EVIDENCE` | `UNCERTAIN` | `evidence` was an empty sequence | `False` |
| `COMPARE_FAILED` | `UNCERTAIN` | `compare_fn` raised an exception | `True` |
| `INVALID_SCORE` | `UNCERTAIN` | `compare_fn` returned something unusable as a score | `True` |
| `EVIDENCE_DISAGREES` | `BLOCKED` | a boolean or scalar-score comparison rejected the answer | `False` |
| `EVIDENCE_CONTRADICTS` | `BLOCKED` | the rich comparator's contradiction score reached its threshold | `False` |
| `INSUFFICIENT_SUPPORT` | `UNCERTAIN` | the rich comparator did not find enough support and did not find a threshold-level contradiction | `False` |

`result.detail` is free text with the specifics of the case. Treat `reason` as the thing to branch on programmatically and `detail` as the thing to log or show a human. The exact wording of `detail` is not part of the stable API.

`checker_failed` is a computed property:

```python
@property
def checker_failed(self) -> bool:
    return self.reason in (COMPARE_FAILED, INVALID_SCORE)
```

It is `True` only when the checker itself is at fault (a broken `compare_fn`, or one returning garbage), as opposed to incomplete input or a real disagreement. `checker_failed=True` usually means "alert an engineer", while the other reasons usually mean "this input or answer didn't check out". It does not detect a comparator that runs without error but has bad logic.

`check()` and `acheck()` results keep `reason` as `None` and `checker_failed` as `False`. Their `detail` is `None` unless the result is `UNCERTAIN`, when it carries the final attempt's failure (§7).

The branching example below includes the two Unreleased reason codes; when using `v0.6.4`, omit those two references.

```python
result = booth.check_with_evidence(
    answer=llm_answer,
    evidence=retrieved_docs,
    compare_fn=my_compare_fn,
)

if result.ok:
    use(result.answer)
elif result.checker_failed:
    log.error(f"compare_fn broke: {result.detail}")
    escalate_to_engineer(result)
elif result.reason in (booth.EVIDENCE_DISAGREES, booth.EVIDENCE_CONTRADICTS):
    log.info(f"Answer didn't match evidence: {result.detail}")
    escalate_to_human_review(result)
elif result.reason in (booth.EMPTY_ANSWER, booth.NO_EVIDENCE, booth.INSUFFICIENT_SUPPORT):
    log.warning(f"Incomplete input or insufficient support: {result.detail}")
    retry_upstream_pipeline()
```

Import the codes from the package root:

```python
from booth import (
    EMPTY_ANSWER, NO_EVIDENCE, EVIDENCE_DISAGREES, COMPARE_FAILED, INVALID_SCORE,
    EVIDENCE_CONTRADICTS, INSUFFICIENT_SUPPORT,  # Unreleased
)
```

---

# 8. `BoothResult`

`check()`, `acheck()`, and `check_with_evidence()` return a `BoothResult`.

The main fields are:

```python
result.answer
result.status
result.confidence
result.evidence_agreement
result.evidence_contradiction  # Unreleased
result.contradiction_threshold  # Unreleased
result.attempts
result.n_attempts
result.ok
result.ambiguous
result.interpretations
result.all_parse_failed
result.call_failed
result.method
result.parsed
result.reason
result.detail
result.checker_failed
result.comparator
result.evidence_threshold
result.evidence_ids
result.evidence_count
result.confidence_threshold  # Unreleased
```

---

## 8.1 `answer`

The resulting answer.

It may be `None` when no usable answer was obtained. This includes the case where the model returned a `dict` or `list` for `answer` instead of a scalar: BOOTH rejects that as a schema violation rather than stringifying it into a misleading result.

A numeric or boolean `answer` (for example `{"answer": 42}`) is not rejected. Since `v0.4.9` it is coerced to its string form (`"42"`), while `result.parsed` keeps the original value. A non-finite number (`NaN`, `Infinity`, `1e400`) is the exception: since `v0.6.2` it is rejected, so it can no longer become the text `"inf"` or `"nan"`.

The `answer` is opaque text. A string that happens to contain JSON, such as `"{\"city\": \"Paris\"}"`, is passed through unchanged, and only a real `dict` or `list` is rejected. If you expect structure inside the answer, check it in a `validator` (`json.loads` plus your own schema).

An empty or whitespace-only `answer` is rejected (as of `v0.4.9`) regardless of how high the reported confidence is. The one exception is an `AMBIGUOUS` attempt: the model may legitimately leave `answer` blank while `interpretations` carries the content.

On a rejected result (`AMBIGUOUS`, `UNCERTAIN`, `BLOCKED`), `.answer` may still hold the last parsed answer, for debugging. Use `result.ok` or `unwrap()` before trusting it.

---

## 8.2 `status`

`status` is the final BOOTH outcome: `booth.ACCEPTED`, `booth.REPAIRED`, `booth.AMBIGUOUS`, `booth.UNCERTAIN`, or `booth.BLOCKED`.

- **`ACCEPTED`**: the answer passed the relevant checks on the first attempt.
- **`REPAIRED`**: an earlier attempt failed, but a retry produced an acceptable result.
- **`AMBIGUOUS`**: the model identified multiple interpretations of the question.
- **`UNCERTAIN`**: BOOTH could not obtain an acceptable result. From `check_with_evidence()`, check `result.reason` (§7.8). From `check()`, check `result.method` and `result.call_failed`.
- **`BLOCKED`**: the answer failed the evidence comparison performed by `check_with_evidence()`. `result.reason` is `EVIDENCE_DISAGREES` for a boolean or scalar-score rejection, or `EVIDENCE_CONTRADICTS` (Unreleased) when the dictionary comparator's contradiction score reaches its threshold.

## 8.3 Recorded thresholds (Unreleased)

`result.confidence_threshold` records the actual `threshold=` used by `check()` or `acheck()`, including when the result is rejected or ambiguous. It is `None` on results from `check_with_evidence()` and defaults to `None` on manually constructed results.

For a valid dictionary evidence result, `result.evidence_contradiction` records the comparator's contradiction score and `result.contradiction_threshold` records the threshold applied to that score. These are `None` for boolean or scalar evidence results, evidence errors, and results from `check()` or `acheck()`. The recorded fields are also available in `result.to_dict()`.

---

# 9. `BoothResult.ok`

`ok` is the convenient success check.

```python
if result.ok:
    print(result.answer)
```

`ok` is `True` only when `result.status` is `ACCEPTED` or `REPAIRED`.

---

## 9.1 `BoothResult.unwrap()`

`unwrap()` is a stricter accessor added in `v0.5.0`. It returns `.answer` as a plain `str` when the result is ok, and raises `BoothRejected` otherwise:

```python
try:
    answer = result.unwrap()
except booth.BoothRejected as e:
    print(f"Rejected: {e.result.status} ({e.result.method})")
    answer = None
```

It uses the same predicate as `.ok`, so the two cannot disagree. It does not change `.answer`, which stays populated on rejected results for debugging.

The benefit is ergonomic: `.answer` is typed `Optional[str]`, so a type checker forces `None` handling at every call site. `unwrap()` returns a plain `str` because rejection becomes an exception instead of a value you might forget to check.

### `BoothRejected`

`BoothRejected` carries the full `BoothResult` as `.result`, so nothing diagnostic is lost:

```python
try:
    answer = result.unwrap()
except booth.BoothRejected as e:
    print(e.result.status)     # e.g. "UNCERTAIN"
    print(e.result.method)     # e.g. "parse_failure"
    print(e.result.reason)     # e.g. "EMPTY_ANSWER", from check_with_evidence()
    print(e.result.attempts)   # full attempt history
```

The exception's message (`str(e)`) intentionally does not include the rejected answer text, because exception messages tend to end up in logs. Read the text explicitly from `e.result.answer` if you need it.

## 9.2 `BoothResult.unwrap_or()`

`unwrap_or(default)` behaves like `unwrap()` but returns `default` instead of raising:

```python
answer = result.unwrap_or("Sorry, I don't have a reliable answer for that.")
```

## 9.3 `BoothResult.checker_failed`

`checker_failed` is `True` only on a `check_with_evidence()` result whose `reason` is `COMPARE_FAILED` or `INVALID_SCORE`. It is always `False` on `check()` and `acheck()` results. See §7.8.

```python
if result.checker_failed:
    alert_engineering(result.detail)
```

## 9.4 `BoothResult.explain()` (Unreleased)

`explain()` returns a one-line summary of a result for logs and debugging. It reads only what the result already holds: no model or comparator calls, and no change to any decision.

```python
result = booth.check(call_llm, "What is the capital of France?")
print(result.explain())
```

Fields are separated by ` | `, in this order, and appear only when they apply:

| Field | Shown |
| --- | --- |
| status, `method` | Always |
| `reason` | When set (`check_with_evidence()` only) |
| `confidence`, or `evidence_agreement` | When there is a score, with its threshold if one was applied |
| `evidence_contradiction` | Dictionary comparator results |
| `attempts` | When there was more than one attempt, or a counted failure |
| `detail` | When `result.detail` is set |

The attempt summary counts call failures, parse failures, validation failures and low-confidence attempts separately. A failed call still has `method=parse_failure`, so read the count to tell the two apart. Ambiguous attempts are never counted as low confidence.

`detail` is shown with `repr()`, so the output stays on one line. Anything over 200 characters is cut and marked `...[truncated]`.

### Example output

Accepted, and accepted after a retry:

```text
ACCEPTED | method=confidence | confidence=0.92 (threshold=0.7)
REPAIRED | method=confidence | confidence=0.95 (threshold=0.7) | attempts=2 (1 low confidence)
```

Uncertain, from low confidence and from a failed call:

```text
UNCERTAIN | method=confidence | confidence=0.4 (threshold=0.7) | attempts=1 (1 low confidence) | detail='confidence 0.4 below threshold 0.7'
UNCERTAIN | method=parse_failure | attempts=1 (1 call failure) | detail='timeout'
```

Blocked, by a score and by a contradiction:

```text
BLOCKED | method=evidence | reason=EVIDENCE_DISAGREES | evidence_agreement=0.62 (threshold=0.7) | detail='score 0.62 below evidence_threshold 0.7'
BLOCKED | method=evidence | reason=EVIDENCE_CONTRADICTS | evidence_agreement=0.1 (threshold=0.7) | evidence_contradiction=0.9 (threshold=0.7) | detail='contradiction 0.9 reached contradiction_threshold 0.7'
```

The format is for humans and may change between versions, so do not parse it: use the result's fields or `to_dict()`. `answer` and `raw_text` are not added, but `detail` can contain sensitive text, including parts of an answer or a request. Review it before logging or sharing.

---

# 10. `BoothResult.confidence`

For `check()` and `acheck()`, `confidence` is the model-reported confidence. For `check_with_evidence()` it is the comparison score when one is available.

---

# 11. `BoothResult.evidence_agreement`

The result produced by the evidence comparison. It is `None` for `check()` and `acheck()` results.

---

# 12. `BoothResult.attempts`

`attempts` contains every LLM attempt made during `check()` or `acheck()`, as `Attempt` objects.

```python
for attempt in result.attempts:
    print(attempt)
```

An attempt contains:

```python
attempt.raw_text
attempt.answer
attempt.confidence
attempt.parse_ok
attempt.error
attempt.ambiguous
attempt.interpretations
attempt.chosen_interpretation
attempt.passed_validation
attempt.validation_error
attempt.parsed
attempt.call_failed
attempt.pre_json_text
```

`check_with_evidence()` results always have `attempts == []`. That is why `result.reason` and `result.detail` (§7.8) exist: they are the diagnostic surface for a path with no attempt history.

---

# 13. `Attempt`

`Attempt` represents one individual LLM attempt. It is useful when you need to inspect what happened across retries.

```python
for index, attempt in enumerate(result.attempts):
    print("Attempt:", index)
    print("Answer:", attempt.answer)
    print("Confidence:", attempt.confidence)
    print("Parsed:", attempt.parse_ok)
```

## `Attempt.raw_text`

The raw text returned by the model (or, for a raised `call_fn`, `"<ExceptionType>: <message>"`; for a non-string return, its `repr`, or `<unrepresentable value>` if `repr` raises).

## `Attempt.answer`

The normalized answer extracted from the parsed response.

## `Attempt.confidence`

The normalized confidence value for that attempt.

## `Attempt.parse_ok`

Whether BOOTH successfully parsed the attempt.

```python
if not attempt.parse_ok:
    print("The attempt failed to parse.")
```

A call whose `call_fn` succeeded but returned a non-string (for example `None`, a dictionary, or a list) is also recorded as a failed attempt rather than raising. Check `attempt.error` for the reason.

## `Attempt.error`

Contains parsing or other attempt-level error information when applicable.

As of `v0.4.9`, a parse failure always carries a specific, human-readable reason (for example `"'confidence' 17.0 is out of the [0.0, 1.0] range"` or `"'answer' was empty or whitespace-only"`). `call_fn` exceptions and non-string returns also populate it. When `parse_fn` is used, a parser exception is recorded as `parse_fn raised <ExceptionType>: <message>`, and a non-dict result as `parsed response was <type>, expected dict`.

## `Attempt.call_failed`

Added in `v0.5.4`. `True` when `call_fn` raised an exception, or returned something other than a string, so there was no response to parse.

```python
if attempt.call_failed:
    print("The call itself failed:", attempt.error)
```

A garbage response is not a call failure: `parse_ok` is `False` but `call_failed` is also `False`. When `call_failed` is `True`, `parse_ok` is always `False`. For the result-level flag, see §17.1.

## `Attempt.ambiguous`

Whether the attempt was identified as ambiguous.

## `Attempt.interpretations`

The interpretations detected for an ambiguous question.

## `Attempt.chosen_interpretation`

The interpretation selected by the model when applicable. Falsy-but-present values such as `0` or `""` are preserved (as strings), not discarded.

## `Attempt.passed_validation`

Whether the custom validator passed. When no validator was supplied, this is always `True`. Since `v0.6.0` it is also set truthfully for an ambiguous attempt (§3.6).

## `Attempt.validation_error`

The validation failure information when validation fails; `None` when no validator is supplied or validation succeeds.

## `Attempt.parsed`

The raw parsed object for that attempt, before BOOTH's own coercion. When `parse_fn` is used, this is the dictionary your parser returned. If parsing failed, `attempt.parsed` is `None`.

## `Attempt.pre_json_text`

Added in `v0.6.0`. The text that came before the JSON object the default parser selected (§3.8), with surrounding whitespace removed.

```python
attempt = result.attempts[-1]
print(attempt.pre_json_text)   # e.g. "12 * 4 = 48, half is 24."
```

It is the natural place to find the model's working when you use `REASONING_SUFFIX` (§3.9). If the reply holds several JSON objects, it is the text before the object BOOTH actually chose (the last valid one), so an earlier draft object appears inside it.

| Case | Value |
| --- | --- |
| The object starts the reply | `""` (an empty string) |
| Text came before the object | that text, stripped |
| The attempt failed to parse | `None` |
| `call_fn` failed | `None` |
| A custom `parse_fn` was used | `None` |

It is a diagnostic field. It does not affect status, confidence, or retries.

---

# 14. `BoothResult.n_attempts`

The number of attempts BOOTH performed. It is equivalent to `len(result.attempts)`. With `max_retries=2` the maximum is `3`.

---

# 15. `BoothResult.ambiguous`

A convenient indication of whether the result is ambiguous. Use it alongside `result.interpretations`.

```python
if result.ambiguous:
    print("The question has multiple interpretations.")
    print(result.interpretations)
```

---

# 16. `BoothResult.interpretations`

The interpretations detected for an ambiguous result.

```text
["Georgia the country", "Georgia the US state"]
```

---

# 17. `BoothResult.all_parse_failed`

Helps distinguish different kinds of `UNCERTAIN` results.

```python
if result.status == booth.UNCERTAIN:
    if result.all_parse_failed:
        print("No attempt produced a valid response format.")
```

If `all_parse_failed` is false, the model may have produced parseable responses that were rejected for another reason, such as validation or insufficient confidence.

This property is specific to `check()` and `acheck()` results. A `check_with_evidence()` result has no attempts, so use `result.reason` (§7.8) there.

---

## 17.1 `BoothResult.call_failed`

`call_failed` is a computed property added in `v0.5.4`. It is `True` when **every** attempt failed because `call_fn` itself failed: it raised an exception (a bad API key, a retired model name, a network error), or returned something other than a string.

```python
result = booth.check(call_llm, "What is the capital of France?")

if result.call_failed:
    alert_engineering(result.attempts[-1].error)
elif result.status == booth.UNCERTAIN:
    print("The model answered, but not acceptably:", result.method)
```

Before `v0.5.4`, a failed call looked exactly like a model that returned garbage: `UNCERTAIN`, `method == "parse_failure"`, `all_parse_failed == True`. Those values are unchanged, so existing code keeps working, but `call_failed` now separates the two cases. The error text is on `result.attempts[-1].error`, and `attempt.call_failed` (§13) says which individual attempts failed.

Like `all_parse_failed`, it looks at the whole history:

- If a call fails once and a retry succeeds, the result is `REPAIRED` and `result.call_failed` is `False`. The first attempt still has `call_failed == True`.
- If a model answers with low confidence and the retry call then fails, `result.call_failed` is `False`. Check the last attempt's `call_failed` in that case.

BOOTH cannot tell a temporary failure from a permanent one without knowing each provider's error types, so a 401 is retried like any other failure. If you expect configuration errors, check `result.call_failed` and stop, or pass `max_retries=0`.

A `parse_fn` failure is not a call failure. Always `False` on `check_with_evidence()` results.

---

# 18. `BoothResult.method`

`method` explains which BOOTH mechanism determined the result: `"ambiguity"`, `"evidence"`, `"parse_failure"`, `"validation"`, or `"confidence"`.

```python
if result.status == booth.UNCERTAIN:
    if result.method == "parse_failure":
        print("No attempt could be parsed.")
    elif result.method == "validation":
        print("The answer never passed validation.")
    elif result.method == "confidence":
        print("Confidence never reached the threshold.")
```

| Method | Meaning |
| --- | --- |
| `ambiguity` | The result was returned because of ambiguity |
| `evidence` | The result came from `check_with_evidence()` |
| `parse_failure` | Every attempt failed to parse (this includes failed `call_fn` calls and failed `parse_fn` results; see §17.1) |
| `validation` | The final determining failure was validation |
| `confidence` | The final determining failure was insufficient confidence |

`method` describes the determining mechanism, not the full history. For a `check()` or `acheck()` result, inspect `result.attempts`. For a `check_with_evidence()` result, inspect `result.reason` and `result.detail`.

Since `v0.6.4`, `result.detail` says why an `UNCERTAIN` result from `check()` or `acheck()` failed. It describes the final attempt only, while `method` follows the last attempt that parsed: after a low-confidence reply followed by an unparseable retry, `method` is `"confidence"` and `detail` reports the parse error.

---

# 19. `BoothResult.parsed`

`parsed` exposes the raw, uncoerced object returned by the model (or, when `parse_fn` is used, the dictionary your parser returned).

```python
result = booth.check(call_llm, "What's the refund window?")

print(result.answer)
print(result.confidence)
print(result.parsed)
```

BOOTH normalizes `answer` to `str`, `confidence` to `float`, and `interpretations` to `list[str]`, but `parsed` preserves the original values. If the model returns `{"answer": "30 days", "confidence": "0.95"}`, then `result.confidence` is `0.95` while `result.parsed["confidence"]` stays `"0.95"`. This is intentional.

## 19.1 Extra fields

Additional fields remain available through `parsed`:

```python
result.parsed.get("source")
```

BOOTH does not validate or sanitize these extra fields.

## 19.2 Which attempt supplies `parsed`?

For `ACCEPTED`, `REPAIRED`, and `AMBIGUOUS`, `parsed` comes from the winning attempt. For `UNCERTAIN` it comes from the last successfully parsed attempt, even if a later attempt failed to parse. If every attempt failed to parse, `result.parsed is None`. For `check_with_evidence()` it is always `None`.

---

# 20. `BoothResult.to_dict()`

`to_dict()` returns a plain dictionary containing the complete result.

```python
payload = result.to_dict()
```

It includes the normal fields and the computed properties `ok`, `method`, `all_parse_failed`, `call_failed`, `n_attempts`, and `checker_failed`. This matters because `dataclasses.asdict(result)` does not include computed properties.

```python
import json

payload = result.to_dict()
print(payload["ok"])
print(payload["method"])
json.dumps(payload)
```

`payload` always contains `"reason"` and `"detail"` (as of `v0.5.1`) and `"call_failed"` (as of `v0.5.4`), and each entry in `payload["attempts"]` is a plain dictionary that includes `call_failed` and, as of `v0.6.0`, `pre_json_text`.

`to_dict()` is useful for logging, queues, monitoring, evaluation pipelines, and JSON serialization.

---

# 21. Status Constants

BOOTH exposes five status constants: `booth.ACCEPTED`, `booth.REPAIRED`, `booth.AMBIGUOUS`, `booth.UNCERTAIN`, `booth.BLOCKED`.

Use these constants instead of hard-coded strings.

```python
if result.status == booth.ACCEPTED:
    print(result.answer)
```

**Note (v0.4.8):** `ACCEPTED` was previously named `VERIFIED`, with no backward-compatible alias. `from booth import VERIFIED` raises `ImportError`, and the status string itself changed (`"VERIFIED"` to `"ACCEPTED"`).

## 21.1 Reason Codes

BOOTH exposes seven reason codes, set only on `check_with_evidence()` results (§7.8):

- Since `v0.5.1`: `booth.EMPTY_ANSWER`, `booth.NO_EVIDENCE`, `booth.EVIDENCE_DISAGREES`, `booth.COMPARE_FAILED`, `booth.INVALID_SCORE`.
- **Unreleased:** `booth.EVIDENCE_CONTRADICTS`, `booth.INSUFFICIENT_SUPPORT`.

These narrow down why a `check_with_evidence()` result came back `UNCERTAIN` or `BLOCKED`; they do not replace `status`.

---

# 22. Default Constants

```python
booth.DEFAULT_THRESHOLD          # 0.7
booth.DEFAULT_MAX_RETRIES        # 1
booth.DEFAULT_MAX_RESPONSE_CHARS # 262144
```

Useful when building application configuration around BOOTH.

## 22.1 Prompt templates

*Added in `v0.6.0`.*

```python
booth.DEFAULT_SUFFIX      # the default output instructions (unchanged since v0.1)
booth.REASONING_SUFFIX    # lets the model reason first, then end with the JSON object
```

Both are plain strings, meant to be passed to `suffix=` (§3.9) or extended:

```python
booth.check(call_llm, prompt, suffix=booth.REASONING_SUFFIX)
booth.check(call_llm, prompt, suffix=booth.DEFAULT_SUFFIX + "\n\nAnswer in one short sentence.")
```

---

# 23. `CompareFn`

`CompareFn` is the public type for evidence comparison functions.

```python
from booth import CompareFn

def compare(answer, evidence):
    return 0.9

compare_fn: CompareFn = compare
```

It receives the answer and a sequence of evidence strings, and returns a boolean, a numeric score, or (Unreleased) a dictionary containing `support`, `contradiction`, and optional `neutral` scores according to the `check_with_evidence()` contract. Because one-shot iterables are converted to a list first, `compare_fn` always receives a sequence.

---

# 24. `ValidatorFn`

`ValidatorFn` is the public type for custom validators.

```python
from booth import ValidatorFn

def is_valid_order_id(answer: str) -> bool:
    return answer.strip().upper().startswith("ORD-")

my_validator: ValidatorFn = is_valid_order_id
```

Useful when type-checking application code that supplies validators to BOOTH.

## 24.1 `ParseFn`

`ParseFn` is the public type for a synchronous parser used with `parse_fn`, added in `v0.5.7`. It accepts the raw string returned by `call_fn` and returns a dictionary, or `None` when parsing fails.

```python
from typing import Optional
from booth import ParseFn

def parse_provider_response(raw: str) -> Optional[dict]:
    return {"answer": "Paris", "confidence": 0.9}

parser: ParseFn = parse_provider_response
```

---

# 25. Complete Synchronous Example

```python
import booth

def call_llm(prompt: str) -> str:
    return llm_client(prompt)

def validate_answer(answer: str):
    if not answer.strip():
        return False, "Answer cannot be empty"
    return True, ""

def ask(prompt: str):
    result = booth.check(
        call_llm,
        prompt,
        threshold=0.7,
        max_retries=1,
        validator=validate_answer,
    )

    if result.status == booth.AMBIGUOUS:
        return {"status": result.status, "interpretations": result.interpretations}

    if result.ok:
        return {"status": result.status, "answer": result.answer, "raw": result.parsed}

    return {"status": result.status, "method": result.method, "answer": None}
```

With a provider-native response format:

```python
result = booth.check(
    call_llm,
    prompt,
    parse_fn=parse_provider_response,
    max_retries=0,
)
```

With reasoning mode, keeping the model's working for your logs:

```python
result = booth.check(call_llm, prompt, suffix=booth.REASONING_SUFFIX)

if result.ok:
    log.debug("working: %s", result.attempts[-1].pre_json_text)
    return result.answer
```

---

# 26. Complete Async Example

```python
import booth

async def call_llm(prompt: str) -> str:
    return await async_llm_client(prompt)

def validate_answer(answer: str) -> bool:
    return bool(answer.strip())

async def ask(prompt: str):
    result = await booth.acheck(
        call_llm,
        prompt,
        threshold=0.7,
        max_retries=1,
        validator=validate_answer,
    )

    if result.ok:
        return result.answer
    return None
```

---

# 27. Combining Text Checking and Evidence Checking

`check()` and `check_with_evidence()` are separate operations.

```python
b_result = booth.check(call_llm, prompt)

if b_result.ok:
    evidence_result = booth.check_with_evidence(b_result.answer, evidence, compare_fn)
```

The two calls produce two independent `BoothResult` objects. BOOTH does not combine them; your application decides the final policy.

```python
if b_result.ok and evidence_result.ok:
    final_answer = b_result.answer
elif evidence_result.checker_failed:
    final_answer = None
    alert_engineering(evidence_result.detail)
else:
    final_answer = None
```

---

# 28. Inspecting Every Attempt

When debugging or evaluating model behavior, inspect `attempts`:

```python
result = booth.check(call_llm, prompt, max_retries=2)

for index, attempt in enumerate(result.attempts):
    print("Attempt:", index)
    print("Raw:", attempt.raw_text)
    print("Working:", attempt.pre_json_text)
    print("Answer:", attempt.answer)
    print("Confidence:", attempt.confidence)
    print("Parsed:", attempt.parse_ok)
    print("Call failed:", attempt.call_failed)
    print("Ambiguous:", attempt.ambiguous)
    print("Validation:", attempt.passed_validation)
    print("Error:", attempt.error)
    print()
```

For a `check_with_evidence()` result there is no attempt history; use `result.reason` and `result.detail` (§7.8).

---

# 29. Public API

The public package exports:

```python
from booth import (
    Attempt,
    BoothResult,
    BoothRejected,
    check,
    acheck,
    check_with_evidence,
    CompareFn,
    ValidatorFn,
    ParseFn,
    ACCEPTED,
    REPAIRED,
    AMBIGUOUS,
    BLOCKED,
    UNCERTAIN,
    EMPTY_ANSWER,
    NO_EVIDENCE,
    EVIDENCE_DISAGREES,
    COMPARE_FAILED,
    INVALID_SCORE,
    EVIDENCE_CONTRADICTS,  # Unreleased
    INSUFFICIENT_SUPPORT,  # Unreleased
    DEFAULT_THRESHOLD,
    DEFAULT_MAX_RETRIES,
    DEFAULT_MAX_RESPONSE_CHARS,
    DEFAULT_SUFFIX,
    REASONING_SUFFIX,
)
```

The three primary functions are `booth.check()`, `booth.acheck()`, and `booth.check_with_evidence()`.

The primary result and type objects are `booth.Attempt`, `booth.BoothResult`, `booth.BoothRejected`, `booth.CompareFn`, `booth.ValidatorFn`, and `booth.ParseFn`.

The status constants are `ACCEPTED`, `REPAIRED`, `AMBIGUOUS`, `UNCERTAIN`, and `BLOCKED`. The reason codes (`check_with_evidence()` results only) are `EMPTY_ANSWER`, `NO_EVIDENCE`, `EVIDENCE_DISAGREES`, `COMPARE_FAILED`, `INVALID_SCORE`, and (Unreleased) `EVIDENCE_CONTRADICTS` and `INSUFFICIENT_SUPPORT`. The default configuration constants are `DEFAULT_THRESHOLD`, `DEFAULT_MAX_RETRIES`, and `DEFAULT_MAX_RESPONSE_CHARS`. The prompt templates are `DEFAULT_SUFFIX` and `REASONING_SUFFIX` (§22.1).

---

# 30. Quick Reference (v0.5.2 to v0.6.4)

Unreleased additions are marked separately below.

## Functions

| Function | Purpose |
| --- | --- |
| `check()` | Run a synchronous LLM checkpoint |
| `acheck()` | Run an asynchronous LLM checkpoint |
| `check_with_evidence()` | Compare an existing answer against supplied evidence |

## Main types

| Type | Purpose |
| --- | --- |
| `Attempt` | Represents one LLM attempt |
| `BoothResult` | Represents the final result |
| `BoothRejected` | Raised by `unwrap()` on a non-ok result |
| `CompareFn` | Type for evidence comparison functions |
| `ValidatorFn` | Type for custom answer validators |
| `ParseFn` | Type for synchronous response parsers (v0.5.7) |

## Result statuses

| Status | Meaning |
| --- | --- |
| `ACCEPTED` | Accepted on the first attempt |
| `REPAIRED` | Accepted after a retry |
| `AMBIGUOUS` | Question has multiple detected interpretations |
| `UNCERTAIN` | No acceptable result was produced |
| `BLOCKED` | Evidence comparison failed |

## `check_with_evidence()` reason codes (v0.5.1+)

| Reason | Status | `checker_failed` |
| --- | --- | --- |
| `EMPTY_ANSWER` | `UNCERTAIN` | `False` |
| `NO_EVIDENCE` | `UNCERTAIN` | `False` |
| `COMPARE_FAILED` | `UNCERTAIN` | `True` |
| `INVALID_SCORE` | `UNCERTAIN` | `True` |
| `EVIDENCE_DISAGREES` | `BLOCKED` | `False` |
| `EVIDENCE_CONTRADICTS` (Unreleased) | `BLOCKED` | `False` |
| `INSUFFICIENT_SUPPORT` (Unreleased) | `UNCERTAIN` | `False` |

See §7.8 for the full breakdown.

## Entry-point argument validation

These arguments raise a clear, specific error at the call site, before any LLM call:

| Argument | Functions | Invalid raises |
| --- | --- | --- |
| `prompt` | `check()`, `acheck()` | `TypeError` if not `str` (v0.5.2) |
| `call_fn` | `check()`, `acheck()` | `TypeError` if not callable (v0.5.2); `check()` rejects an async one and `acheck()` a sync one |
| `threshold` | `check()`, `acheck()` | `ValueError` if outside `[0.0, 1.0]` |
| `max_retries` | `check()`, `acheck()` | `TypeError` if not `int`; `ValueError` if negative |
| `on_attempt` | `check()`, `acheck()` | `TypeError` if not callable (v0.5.3); `check()` also rejects an async one |
| `validator` | `check()`, `acheck()` | `TypeError` if not callable (v0.5.5) or if `async def` (v0.6.2) |
| `parse_fn` | `check()`, `acheck()` | `TypeError` if not callable or if `async def` (v0.5.7) |
| `suffix` | `check()`, `acheck()` | `TypeError` if not `str`; `ValueError` if empty or whitespace-only (v0.6.0) |
| `max_response_chars` | `check()`, `acheck()` | `TypeError` if not `int`/`None` or if `bool`; `ValueError` if less than 1 (v0.6.3) |
| `answer` | `check_with_evidence()` | `TypeError` if not `str`/`None` (v0.4.9) |
| `evidence` | `check_with_evidence()` | `TypeError` if a bare `str`, `bytes` or `bytearray` (v0.6.3), or not a collection or iterable at all, such as an `int` (v0.6.4) |
| `evidence_threshold` | `check_with_evidence()` | `TypeError` if not a real number; `ValueError` if outside `[0.0, 1.0]` |
| `contradiction_threshold` (Unreleased) | `check_with_evidence()` | `TypeError` if not a real number (including `bool`); `ValueError` if outside `[0.0, 1.0]` |
| `comparator` | `check_with_evidence()` | `TypeError` if not a `str` or `None` (v0.6.4) |
| `evidence_ids` | `check_with_evidence()` | `TypeError` if a bare `str`, `bytes` or `bytearray` or a non-`str` item; `ValueError` if its length differs from the evidence (v0.6.4) |

## Unreleased

| Change | Kind | Details |
| --- | --- | --- |
| Dictionary comparator results and `contradiction_threshold=` | Added | §7.3, §7.5 |
| `confidence_threshold` on `BoothResult` | Added | §8.3 |
| `BoothResult.explain()` | Added | §9.4 |
| Text that cannot be encoded as UTF-8 is a parse failure | Changed | §3.8 |
| A coroutine returned by `on_attempt` raises `TypeError` | Changed | §6.2 |

## New in v0.6.4

| Change | Kind | Details |
| --- | --- | --- |
| `comparator=` and `evidence_ids=` on `check_with_evidence()`, and four audit fields on `BoothResult` | Added | §7.6 |
| `detail` explains an `UNCERTAIN` result from `check()` / `acheck()` | Changed | §7, §7.8, §18 |
| The parser skips a `{` that cannot start an object and stops after 256 failed decodes | Changed | §3.8, §3.10 |
| A stopped scan reports `JSON scan stopped after 256 failed decode attempts` | Changed | §3.8 |
| A non-collection `evidence`, such as an `int`, raises a clear `TypeError` | Changed | §7.2 |
| `comparator=` is type-checked and `evidence_ids` is checked on the empty-answer path | Changed | §7.6 |

A reply with 256 or more failed decode attempts before its real JSON object is now a parse failure instead of a full scan. The other changes add fields or turn a raw error into a clear one.

## New in v0.6.3

| Change | Kind | Details |
| --- | --- | --- |
| `max_response_chars=` on `check()` / `acheck()` | Added | §3.10 |
| `DEFAULT_MAX_RESPONSE_CHARS` | Added | §3.10 |
| The size cap is on by default | Changed | §3.10 |
| A bare `str`, `bytes` or `bytearray` as evidence raises `TypeError` | Changed | §7.2 |
| A `parse_fn` that returns a coroutine is a parse failure | Fixed | §3.7 |

A reply longer than the default cap is now a parse failure instead of being parsed. Pass `max_response_chars=None` to keep the previous behaviour. A bare string passed as evidence used to reach your comparator as one string; it now raises, and an empty string no longer returns `NO_EVIDENCE`.

## New in v0.6.0

| Change | Kind | Details |
| --- | --- | --- |
| `suffix=` on `check()` / `acheck()` | Added | §3.9 |
| `DEFAULT_SUFFIX`, `REASONING_SUFFIX` | Added | §3.9, §22.1 |
| The same suffix on every attempt and retry | Added | §3.4, §3.9 |
| `Attempt.pre_json_text` | Added | §3.8, §13 |
| The validator runs on ambiguous attempts | Changed | §3.6, §4 |

The default prompt, the default retry wording, and the status BOOTH returns for an existing call are unchanged.

## New in v0.6.2

| Change | Kind | Details |
| --- | --- | --- |
| A repeated top-level key is a parse failure | Changed | §3.8 |
| A non-finite `answer` is a parse failure | Changed | §3.8, §8.1 |
| An `async def` validator raises `TypeError` upfront | Changed | §3.6 |

All three turn a reply BOOTH used to accept by guessing, or an error it used to find late, into a clear rejection. The default prompt is unchanged.

## Important result properties

```python
result.answer
result.status
result.confidence
result.evidence_agreement
result.evidence_contradiction  # Unreleased
result.contradiction_threshold  # Unreleased
result.attempts
result.n_attempts
result.ok
result.ambiguous
result.interpretations
result.all_parse_failed
result.call_failed
result.method
result.parsed
result.reason
result.detail
result.checker_failed
result.comparator
result.evidence_threshold
result.evidence_ids
result.evidence_count
result.confidence_threshold  # Unreleased
```

## Readable summary (Unreleased)

```python
result.explain()            # one line for humans (§9.4)
```

## Strict accessors

```python
result.unwrap()             # str, or raises BoothRejected
result.unwrap_or(default)   # str, or `default` if not ok
```

Use these when you want a plain `str` back instead of handling `Optional[str]` at every call site (§9.1, §9.2).

## Result serialization

```python
result.to_dict()
```

---

# 31. The Core Mental Model

```text
check()
  │
  ├── build the prompt   (your prompt + the suffix)
  │
  ├── call the LLM       (call_fn returns a string)
  │
  ├── parse the response (default extraction, or parse_fn)
  │
  ├── run validator      (if supplied, on every attempt that parsed)
  │
  ├── detect ambiguity   (returns AMBIGUOUS immediately)
  │
  ├── check confidence
  │
  ├── retry when appropriate (same suffix on every retry)
  │
  └── return BoothResult
```

For evidence:

```text
check_with_evidence()
  │
  ├── check evidence type    → bare str or bytes? TypeError
  ├── receive answer         → empty/whitespace? reason=EMPTY_ANSWER
  ├── receive evidence       → empty sequence?   reason=NO_EVIDENCE
  ├── call compare_fn        → raised?           reason=COMPARE_FAILED
  ├── interpret the result   → unusable score?   reason=INVALID_SCORE
  ├── boolean result        → false?             reason=EVIDENCE_DISAGREES
  ├── scalar score          → below threshold?   reason=EVIDENCE_DISAGREES
  ├── dictionary (Unreleased)
  │   ├── contradiction reaches its threshold?  reason=EVIDENCE_CONTRADICTS
  │   └── otherwise, support below threshold?    reason=INSUFFICIENT_SUPPORT
  │       (sufficient support → ACCEPTED)
  └── return BoothResult
```

And for asynchronous applications:

```text
acheck()
  │
  └── same checkpoint process as check(), using asynchronous LLM calls
```

BOOTH provides the checkpoint and retry mechanics while leaving the LLM provider, evidence retrieval, comparison logic, and application-specific validation under your application's control.