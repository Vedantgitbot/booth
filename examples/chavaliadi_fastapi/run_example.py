"""A POST /ask endpoint that gates a Groq answer with booth.acheck().

Run the demo (sends real requests through the app, in-process):
    python run_example.py

Or serve it and call it with curl:
    uvicorn run_example:app
    curl -X POST localhost:8000/ask -H "Content-Type: application/json" \
         -d '{"question": "What is the capital of France?"}'
"""

import asyncio
import os

import booth
import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from groq import AsyncGroq
from pydantic import BaseModel

MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")

API_KEY = os.environ.get("GROQ_API_KEY")
if not API_KEY:
    raise RuntimeError("Set the GROQ_API_KEY environment variable.")

client = AsyncGroq(api_key=API_KEY)
app = FastAPI()


class AskRequest(BaseModel):
    question: str


async def call_groq(prompt: str) -> str:
    """The async call_fn booth.acheck() needs: prompt in, model text out."""
    response = await client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=512,
    )
    return response.choices[0].message.content or ""


@app.post("/ask")
async def ask(body: AskRequest):
    result = await booth.acheck(call_groq, body.question)

    if result.ok:
        return {"answer": result.answer}

    if result.call_failed:
        return JSONResponse(status_code=502, content={"detail": "The model call failed."})

    # Rejected by BOOTH: report why, but never return the answer.
    return JSONResponse(
        status_code=422,
        content={"status": result.status, "method": result.method},
    )


QUESTIONS = [
    "What is the capital of France?",
    "Is it bigger?",
]


async def demo() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo") as http:
        for question in QUESTIONS:
            response = await http.post("/ask", json={"question": question})
            print(f"Q: {question}")
            print(f"   -> {response.status_code} {response.json()}\n")


if __name__ == "__main__":
    asyncio.run(demo())