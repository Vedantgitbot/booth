# FastAPI + booth.acheck() with Groq

## Overview

| Item | Value |
|---|---|
| Provider | Groq |
| Model | openai/gpt-oss-20b |
| Date | 2026-12-22 |
| BOOTH Version | boothpy 0.6.3 |
| Function | `booth.acheck()` inside a FastAPI `POST /ask` endpoint |
| Environment | macOS, Python 3.13.4, fastapi 0.135.2, groq 1.7.0, httpx 0.29.0, pydantic 2.12.5 |

## Setup

    pip install boothpy fastapi httpx groq uvicorn
    export GROQ_API_KEY=...        # your own key; never commit it
    python3 run_example.py

The model can be changed with the `GROQ_MODEL` environment variable.

## Test Results

| Question | HTTP status | Response body |
|---|---|---|
| What is the capital of France? | 200 | `{'answer': 'Paris'}` |
| Is it bigger? | 422 | `{'status': 'AMBIGUOUS', 'method': 'ambiguity'}` |
| Both questions, with `GROQ_API_KEY=invalid` | 502 | `{'detail': 'The model call failed.'}` |

## What didn't work

My first run used `llama-3.3-70b-versatile`. Groq returned a 404
(`model_not_found`) because that model is not available on my account, and
the endpoint turned the failed call into a 502. I switched the default to
`openai/gpt-oss-20b`.

## Key Observations

- ACCEPTED and REPAIRED results (`result.ok`) return the answer with 200.
- Any other BOOTH status returns 422 with the status and method. The answer
  is never sent to the client.
- A failed model call (`result.call_failed`) returns 502, separate from a
  BOOTH rejection.
- A vague follow-up with no context ("Is it bigger?") was rejected as
  AMBIGUOUS instead of getting a guessed answer.