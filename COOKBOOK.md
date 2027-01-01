# BOOTH Cookbook

Short, complete recipes for putting BOOTH into an application. The recipes were run with `v0.6.4`, except recipes 4 and 5, which need the unreleased code on `main` until `v0.6.5` is out.

[TUTORIAL.md](TUTORIAL.md) explains each function and parameter, and [USECASES.md](USECASES.md) explains where BOOTH fits. This file shows whole flows: what to call, what to do with each outcome, and what to watch for in production.

## Before you start

- Install BOOTH with `pip install boothpy`. Nothing else is needed: the recipes use only BOOTH and the standard library.
- Every recipe is one file you can paste and run. The text under **Output** is what it printed.
- The model is a stand-in: a small function that returns a fixed reply, so you need no API key and get the same output each time. Replace it with your own client. For real provider calls see [`examples/`](examples).
- The stand-ins show how BOOTH handles a reply. They say nothing about how often a real model gets the answer right.

## Recipes

1. [Check a RAG answer before you return it](#1-check-a-rag-answer-before-you-return-it)
2. [Check many questions at once with `acheck()`](#2-check-many-questions-at-once-with-acheck)
3. [Put a checkpoint between two agents](#3-put-a-checkpoint-between-two-agents)
4. [Write a comparator that notices conflicting passages](#4-write-a-comparator-that-notices-conflicting-passages)
5. [Keep an audit record of each decision](#5-keep-an-audit-record-of-each-decision)
6. [Handle provider failures, retries and `UNCERTAIN`](#6-handle-provider-failures-retries-and-uncertain)
7. [Give the model room to reason](#7-give-the-model-room-to-reason)
8. [Enforce a business rule with `validator=`](#8-enforce-a-business-rule-with-validator)

---

## 1. Check a RAG answer before you return it

**Use it when** your application answers from retrieved documents and a wrong answer is worse than no answer.

There are two checkpoints. `check()` rejects a reply that is unusable, ambiguous or unsure. `check_with_evidence()` then compares the accepted answer with the passages the model was given.

```python
import re

import booth

DOCS = {
    "refund-policy": "Customers can request a refund within 45 days of purchase.",
    "shipping": "Standard shipping takes 5 business days.",
}


def retrieve(question):
    """Stand-in for your vector store or search index."""
    words = set(re.findall(r"[a-z]+", question.lower()))
    return {k: v for k, v in DOCS.items() if words & set(k.split("-"))}


def call_llm(prompt):
    """Stand-in for your model. It gets the refund period wrong."""
    answer = "90 days" if "refund" in prompt else "5 business days"
    return f'{{"ambiguous": false, "answer": "{answer}", "confidence": 0.95}}'


def numbers_are_in_evidence(answer, evidence):
    """True when the answer has a number and every number is in a passage."""
    found = set(re.findall(r"\d+", " ".join(evidence)))
    wanted = set(re.findall(r"\d+", answer))
    return bool(wanted) and wanted <= found


def answer_question(question):
    passages = retrieve(question)
    if not passages:
        return "No document covers that."  # no reason to pay for a model call

    context = "\n".join(passages.values())
    draft = booth.check(call_llm, f"Context:\n{context}\n\nQuestion: {question}")
    if not draft.ok:
        return f"No reliable answer ({draft.status})."

    grounded = booth.check_with_evidence(
        draft.answer,
        list(passages.values()),
        numbers_are_in_evidence,
        evidence_ids=list(passages),
    )
    if not grounded.ok:
        return f"No reliable answer ({grounded.status}, checked {grounded.evidence_ids})."

    return f"{grounded.answer} (source: {', '.join(passages)})"


print(answer_question("How long does shipping take?"))
print(answer_question("What is the refund period?"))
print(answer_question("Do you sell gift cards?"))
```

**Output**

```text
5 business days (source: shipping)
No reliable answer (BLOCKED, checked ['refund-policy']).
No document covers that.
```

**In production**

- The comparator decides how good this gate is. This one looks only at numbers: it would accept "45 weeks", and it rejects a correct answer that has no number. [Recipe 4](#4-write-a-comparator-that-notices-conflicting-passages) goes further, and [the comparator study](examples/camerontjs-dot_compare_fn) compares a keyword matcher with an NLI model.
- Agreement with a passage is not proof. If retrieval returns an outdated policy, an answer that matches it is accepted.
- For a full pipeline with LangChain, FAISS and a local model, see [`examples/Harithalakshmikt_langchain_flan`](examples/Harithalakshmikt_langchain_flan).

---

## 2. Check many questions at once with `acheck()`

**Use it when** you are in an async application, such as a web endpoint or a batch job, and one slow model call must not hold up the rest.

BOOTH sets no timeout and no concurrency limit. Put both in your `call_fn`: a timeout raised there becomes a normal failed attempt, so the other questions carry on.

```python
import asyncio

import booth


async def ask_provider(prompt):
    """Stand-in for an async client. One question never gets a reply in time."""
    await asyncio.sleep(60 if "slow" in prompt else 0.01)
    return '{"ambiguous": false, "answer": "done", "confidence": 0.9}'


async def main():
    slots = asyncio.Semaphore(2)  # at most two calls in flight

    async def call_llm(prompt):
        async with slots:
            return await asyncio.wait_for(ask_provider(prompt), timeout=0.5)

    questions = ["first question", "a slow question", "third question"]
    results = await asyncio.gather(
        *(booth.acheck(call_llm, q, max_retries=0) for q in questions)
    )

    for question, result in zip(questions, results):
        if result.ok:
            print(f"{question}: {result.answer}")
        elif result.call_failed:
            print(f"{question}: the model call failed")
        else:
            print(f"{question}: {result.status}")


asyncio.run(main())
```

**Output**

```text
first question: done
a slow question: the model call failed
third question: done
```

**In production**

- With retries on, the timeout applies to each attempt. The longest wait is about `timeout * (max_retries + 1)`, plus the time spent waiting for a slot.
- The recipe takes the slot before the timer starts, so time spent waiting for a slot is not counted against the call.
- `validator`, `parse_fn` and `compare_fn` are synchronous, and they block the event loop while they run. Run a slow comparator in a thread: `await asyncio.to_thread(booth.check_with_evidence, answer, evidence, compare_fn)`.
- For a FastAPI endpoint that maps each outcome to an HTTP status, see [`examples/chavaliadi_fastapi`](examples/chavaliadi_fastapi).

---

## 3. Put a checkpoint between two agents

**Use it when** one agent's output becomes the next agent's input, and a bad hand-off would set off a real action.

`unwrap()` suits this. It returns a plain string or raises `BoothRejected`, so the next agent cannot run on an answer that was not accepted.

```python
import json

import booth

ORDERS = {"ORD-1001", "ORD-1002"}


def intake_agent(prompt):
    """Stand-in for the agent that reads a message and finds the order."""
    order = "ORD-1001" if "ORD-1001" in prompt else "ORD-7777"
    return json.dumps({"ambiguous": False, "answer": order, "confidence": 0.97})


def refund_agent(order_id):
    """Stand-in for the agent that acts. It must only see a real order."""
    return f"refund opened for {order_id}"


def is_known_order(answer):
    if answer not in ORDERS:
        return False, "There is no such order. Copy the order ID from the message."
    return True, ""


def handle(message):
    prompt = f"Which order is this message about? Answer with the order ID.\n\n{message}"
    try:
        order_id = booth.check(intake_agent, prompt, validator=is_known_order).unwrap()
    except booth.BoothRejected as exc:
        result = exc.result
        return f"sent to a person: {result.method} failed after {result.n_attempts} attempts"
    return refund_agent(order_id)


print(handle("Please refund ORD-1001, it arrived broken."))
print(handle("Please refund my last order."))
```

**Output**

```text
refund opened for ORD-1001
sent to a person: validation failed after 2 attempts
```

**In production**

- The validator checks a fact the application already knows, that the order exists. This is stronger than the model's own confidence, which was 0.97 for the invented order too.
- It does not check that the order belongs to the person asking. Do that in your own code before the refund, together with any other permission check. BOOTH is [not a security boundary](USECASES.md#19-do-not-use-booth-as-a-security-boundary).
- Pass on only the unwrapped answer, not the first agent's raw reply, so text from the message does not travel further down the chain.

---

## 4. Write a comparator that notices conflicting passages

**Use it when** your evidence can disagree with itself, for example an old and a new version of one policy.

A comparator that returns `True` as soon as one passage agrees hides the passage that does not. Return a dictionary with `support` and `contradiction` instead, and BOOTH checks the contradiction first.

```python
import re

import booth


def days(text):
    return set(re.findall(r"(\d+) days", text))


def compare_periods(answer, evidence):
    """Report the best support and the worst contradiction over all passages."""
    claimed = days(answer)
    support = contradiction = 0.0
    for passage in evidence:
        stated = days(passage)
        if not claimed or not stated:
            continue  # this passage says nothing about a period
        if claimed <= stated:
            support = 1.0
        else:
            contradiction = 1.0
    return {"support": support, "contradiction": contradiction}


CURRENT = "Refunds are accepted within 45 days."
OLD = "Refunds are accepted within 30 days."
UNRELATED = "Our office is closed on public holidays."

for name, evidence in [
    ("current policy", [CURRENT, UNRELATED]),
    ("current and old policy", [CURRENT, OLD]),
    ("nothing relevant", [UNRELATED]),
]:
    result = booth.check_with_evidence("You have 45 days.", evidence, compare_periods)
    print(f"{name}: {result.status} {result.reason}")
```

**Output**

```text
current policy: ACCEPTED None
current and old policy: BLOCKED EVIDENCE_CONTRADICTS
nothing relevant: UNCERTAIN INSUFFICIENT_SUPPORT
```

**In production**

- The three outcomes call for different actions. `EVIDENCE_CONTRADICTS` means someone should look at the documents, while `INSUFFICIENT_SUPPORT` usually means retrieval missed the right passage.
- This comparator treats every other period as a conflict, so a passage saying "delivery takes 14 days" would block a correct refund answer. Pass only passages about the same subject, or use an NLI model that returns the same two scores.
- Combine the passages the way this one does. Averaging the scores would let several agreeing passages hide one that disagrees.
- If the comparator itself breaks, the result is `UNCERTAIN` with `checker_failed` set to `True`. Alert on that: it is a bug, not a bad answer.

---

## 5. Keep an audit record of each decision

**Use it when** you need to answer "why did we send this?" weeks later, or want to see which checks reject the most.

`to_dict()` gives you the whole decision, including every attempt. Choose what to store, because the attempts hold the model's raw replies.

```python
import json

import booth

replies = iter([
    "Sorry, I am not sure what you mean.",
    '{"ambiguous": false, "answer": "Paris", "confidence": 0.92}',
])


def call_llm(prompt):
    """Stand-in model: the first reply is not JSON, the second one is fine."""
    return next(replies)


def audit_record(request_id, result):
    data = result.to_dict()
    record = {
        "request_id": request_id,
        "booth_version": booth.__version__,
        "threshold": data["confidence_threshold"],
    }
    for field in ("status", "ok", "method", "confidence", "detail"):
        record[field] = data[field]
    record["attempts"] = [
        {k: a[k] for k in ("parse_ok", "call_failed", "confidence", "error")}
        for a in data["attempts"]
    ]
    return record


result = booth.check(call_llm, "What is the capital of France?")
print(json.dumps(audit_record("req-42", result), indent=2))
```

**Output**

```text
{
  "request_id": "req-42",
  "booth_version": "0.6.4",
  "threshold": 0.7,
  "status": "REPAIRED",
  "ok": true,
  "method": "confidence",
  "confidence": 0.92,
  "detail": null,
  "attempts": [
    {
      "parse_ok": false,
      "call_failed": false,
      "confidence": null,
      "error": "no candidate contained a valid JSON object"
    },
    {
      "parse_ok": true,
      "call_failed": false,
      "confidence": 0.92,
      "error": null
    }
  ]
}
```

**In production**

- In a service, write the record as one line, `json.dumps(record)`, to your log or queue, and add a timestamp.
- The record leaves out `raw_text` and `answer`, which can hold personal data. `error` and `detail` can also quote a provider's or a validator's message, so check what yours put there.
- To see attempts while they happen, pass `on_attempt=`. An exception from that callback stops the check, so catch your logger's errors inside it.
- For `check_with_evidence()`, add `comparator`, `evidence_ids`, `evidence_threshold`, `reason` and `evidence_agreement` to the fields. [`examples/YashK2803_audit_record`](examples/YashK2803_audit_record) shows two complete records.

---

## 6. Handle provider failures, retries and `UNCERTAIN`

**Use it when** an outage, a bad reply and an unsure model need different reactions.

A failed call does not raise. It comes back as `UNCERTAIN`, as a badly formatted or unsure answer does. BOOTH retries at once and cannot tell a rate limit from a wrong key, so wait and retry inside `call_fn`, where you know the error types.

```python
import time

import booth


class RateLimited(Exception):
    """Stand-in for your provider's temporary error."""


class BadKey(Exception):
    """Stand-in for your provider's permanent error."""


def with_backoff(call, tries=3, delay=0.01):
    """Wait and try again after a temporary error. Let any other error out."""

    def call_fn(prompt):
        for n in range(tries):
            try:
                return call(prompt)
            except RateLimited:
                if n == tries - 1:
                    raise
                time.sleep(delay * 2**n)

    return call_fn


def scripted(*steps):
    """Stand-in model: returns or raises each step in turn."""
    remaining = iter(steps)

    def call(prompt):
        step = next(remaining)
        if isinstance(step, Exception):
            raise step
        return step

    return call


def next_step(result):
    if result.ok:
        return f"use the answer: {result.answer}"
    if result.call_failed:
        return f"page the on-call engineer: {result.detail}"
    if result.status == booth.AMBIGUOUS:
        return "ask the user what they meant"
    if result.all_parse_failed:
        return "check the prompt and the model: no reply could be read"
    return f"send to a person: {result.detail}"


GOOD = '{"ambiguous": false, "answer": "Paris", "confidence": 0.95}'
UNSURE = '{"ambiguous": false, "answer": "Lyon", "confidence": 0.3}'

for name, model in [
    ("busy, then fine", scripted(RateLimited("429"), RateLimited("429"), GOOD)),
    ("wrong key", scripted(BadKey("401"))),
    ("not JSON", scripted("Paris, I think.")),
    ("unsure", scripted(UNSURE)),
]:
    result = booth.check(with_backoff(model), "What is the capital of France?", max_retries=0)
    print(f"{name} -> {next_step(result)}")
```

**Output**

```text
busy, then fine -> use the answer: Paris
wrong key -> page the on-call engineer: 401
not JSON -> check the prompt and the model: no reply could be read
unsure -> send to a person: confidence 0.3 below threshold 0.7
```

**In production**

- The two kinds of retry multiply. `tries=3` with `max_retries=1` can make six calls for one question. The recipe sets `max_retries=0` to keep them apart; raise it when you want the model to reconsider a poor answer.
- Many provider SDKs already retry temporary errors. If yours does, leave out `with_backoff` and set the SDK's limit instead.
- `call_failed` is `True` only when every attempt failed that way. After a mixed run, look at `result.attempts[-1].call_failed`.
- A retry is another try, not a correction. See [USECASES.md §21](USECASES.md#21-do-not-assume-retry-means-correction).

---

## 7. Give the model room to reason

**Use it when** the question needs several steps, such as arithmetic or dates, and accuracy drops under the default JSON-only instruction.

`REASONING_SUFFIX` lets the model work first and end with the JSON object. BOOTH reads the object and keeps the working in `pre_json_text`.

```python
import booth

FULL = """The trip starts at 15:40 and takes 95 minutes.
15:40 plus 60 minutes is 16:40, plus 35 minutes is 17:15.
{"ambiguous": false, "answer": "17:15", "confidence": 0.93}"""


def call_llm(prompt, max_chars=2000):
    """Stand-in model. max_chars plays the part of an output-token limit."""
    return FULL[:max_chars]


question = "A train leaves at 15:40 and the trip takes 95 minutes. When does it arrive?"

result = booth.check(call_llm, question, suffix=booth.REASONING_SUFFIX)
print(result.status, result.answer)
print("working:", result.attempts[-1].pre_json_text)

short = booth.check(
    lambda prompt: call_llm(prompt, max_chars=80),
    question,
    suffix=booth.REASONING_SUFFIX,
    max_retries=0,
)
print(short.status, short.method, short.answer)
```

**Output**

```text
ACCEPTED 17:15
working: The trip starts at 15:40 and takes 95 minutes.
15:40 plus 60 minutes is 16:40, plus 35 minutes is 17:15.
UNCERTAIN parse_failure None
```

**In production**

- The second call shows the usual mistake: the output limit cut the reply off before the JSON object. Raise the token limit in your `call_fn` when you switch to this suffix.
- Replies are longer, so they cost more and take longer. Use the suffix on the questions that need it, not everywhere. [The benchmark](examples/Vedantgitbot_latency_accuracy) has measured numbers, and [TROUBLESHOOTING entry 10](TROUBLESHOOTING.md#10-accuracy-drops-on-reasoning-heavy-tasks-maths-multi-step-questions) says when it did not help.
- Keep the working for debugging, but do not treat it as evidence. It is text from the same model that gave the answer.

---

## 8. Enforce a business rule with `validator=`

**Use it when** an answer can be well formed and confident and still break a rule of your application.

A validator that returns `(False, reason)` puts the reason in the retry prompt, so the model is told what to fix. Build the validator per request when the rule depends on who is asking.

```python
import booth


def call_llm(prompt):
    """Stand-in model: offers too much, then follows the reason it is given."""
    answer = "10%" if "at most 15%" in prompt else "40%"
    return f'{{"ambiguous": false, "answer": "{answer}", "confidence": 0.98}}'


def discount_up_to(limit):
    """Return a validator for one customer's limit."""

    def validate(answer):
        number = answer.strip().rstrip("%")
        if not number.isdecimal():
            return False, "Answer with a whole percentage only, for example 5%."
        if int(number) > limit:
            return False, f"The discount for this customer is at most {limit}%."
        return True, ""

    return validate


result = booth.check(
    call_llm,
    "What discount should we offer this customer?",
    validator=discount_up_to(15),
)

print(result.status, result.answer)
for attempt in result.attempts:
    print(attempt.answer, attempt.confidence, attempt.validation_error or "passed")
```

**Output**

```text
REPAIRED 10%
40% 0.98 The discount for this customer is at most 15%.
10% 0.98 passed
```

**In production**

- Write the reason for the model: say what is wrong and what a good answer looks like. It is sent to your provider, so leave out anything private.
- State the rule in the prompt too, or through [`suffix=`](USECASES.md#41-tell-the-model-the-format-suffix). Then the first attempt can pass and you save a call.
- Keep validators fast and free of side effects, because they run on every attempt that parsed. An exception inside one counts as a failed validation.
- If plain code can work out the answer, use plain code. See [USECASES.md §23](USECASES.md#23-do-not-use-booth-when-deterministic-logic-is-better).

---

## Where to go next

| You want to | Read |
| --- | --- |
| Look up a parameter, field or status | [TUTORIAL.md](TUTORIAL.md) |
| Decide whether BOOTH fits | [USECASES.md](USECASES.md) |
| Work out an unexpected result | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| See runs against real providers | [`examples/`](examples) |
