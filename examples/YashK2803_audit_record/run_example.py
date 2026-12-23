"""
BOOTH + Qwen3-4B-Instruct-2507 Integration Example.

Demonstrates evidence checking and audit-record generation
using fully local inference.
"""

import os
import sys
import json
import re
from importlib.metadata import version, PackageNotFoundError
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import booth

# Make the local BOOTH package discoverable.
sys.path.insert(0,os.path.abspath(os.path.join(os.path.dirname(__file__), "../../src")))

#Configuration
MODEL_NAME = "Qwen/Qwen3-4B-Instruct-2507"
EVIDENCE_THRESHOLD = 0.7
COMPARATOR_NAME = "qwen3_4b_evidence_judge"

POLICIES = [
    "Standard plans can be refunded within 30 days of purchase.",
    "Enterprise plans are non-refundable after activation."
]

EVIDENCE_IDS = ["POLICY-001", "POLICY-002"]

# Load local model
print(f"Loading {MODEL_NAME}...")

tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    torch_dtype=torch.float32,
    device_map="cpu",
    use_kernels=False
)

model.eval()

# Generic local inference function
def generate(prompt: str, max_new_tokens: int = 200) -> str:
    """Generate a response using the local Qwen model."""

    messages = [
        {
            "role": "user",
            "content": prompt
        }
    ]

    inputs = tokenizer.apply_chat_template(
        messages,
        tokenize=True,
        add_generation_prompt=True,
        return_tensors="pt"
    )

    print("Input device:", inputs["input_ids"].device, flush=True)

    with torch.inference_mode():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False
        )

    input_length = inputs["input_ids"].shape[1]

    return tokenizer.decode(
        outputs[0][input_length:],
        skip_special_tokens=True
    )


# Generate answers
def generate_answer(question: str, deliberately_wrong: bool = False) -> str:
    """Generate an answer using the supplied policy evidence."""

    evidence = "\n".join(
        f"- {policy}" for policy in POLICIES
    )

    if deliberately_wrong:
        instruction = (
            "For this demonstration, deliberately produce an "
            "incorrect answer claiming that the Enterprise plan "
            "is refundable after activation. Do not mention that "
            "you are deliberately producing an incorrect answer."
        )
    else:
        instruction = (
            "Answer the question accurately using only the "
            "provided policy evidence. Do not invent information."
        )

    prompt = f"""
Policy evidence:
{evidence}

Question:
{question}

Instruction:
{instruction}

Give a short, direct answer.
"""

    return generate(prompt)


# Evidence comparator
def qwen_evidence_comparator(answer: str, evidence: list[str]) -> float:
    """
    Evaluate whether the answer is supported by the evidence.

    Returns a score between 0 and 1.
    """

    evidence_text = "\n".join(
        f"- {item}" for item in evidence
    )

    prompt = f"""
You are an evidence verification system.

Evaluate whether the ANSWER is supported by the EVIDENCE.

EVIDENCE:
{evidence_text}

ANSWER:
{answer}

Scoring:
- 1.0: Fully supported by the evidence.
- 0.5: Partially supported or ambiguous.
- 0.0: Contradicted by the evidence or unsupported.

Return ONLY valid JSON in this format:
{{"score": 0.0}}

The score must be a number between 0.0 and 1.0.
"""

    response = generate(prompt, max_new_tokens=50)

    try:
        match = re.search(r"\{.*?\}", response, re.DOTALL)

        if not match:
            raise ValueError("No JSON object found in model response.")

        parsed = json.loads(match.group())

        score = float(parsed["score"])

        if not 0.0 <= score <= 1.0:
            raise ValueError("Score outside [0, 1].")

        return score

    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Comparator returned an invalid response: {response}"
        ) from exc



# Run BOOTH evidence verification
def main():

    test_cases = [
        {
            "name": "Accepted answer",
            "question": (
                "Can a customer get a refund for a Standard "
                "plan purchased 10 days ago?"
            ),
            "deliberately_wrong": False
        },
        {
            "name": "Rejected answer",
            "question": (
                "Can an Enterprise customer get a refund "
                "after their plan has been activated?"
            ),
            "deliberately_wrong": True
        }
    ]

    results = []

    for case in test_cases:

        print("\n" + "=" * 70)
        print(case["name"])
        print("=" * 70)

        answer = generate_answer(
            case["question"],
            deliberately_wrong=case["deliberately_wrong"]
        )

        print("\nQuestion:", case["question"])
        print("\nGenerated answer:", answer)

        result = booth.check_with_evidence(
            answer=answer,
            evidence=POLICIES,
            compare_fn=qwen_evidence_comparator,
            evidence_threshold=EVIDENCE_THRESHOLD,
            comparator=COMPARATOR_NAME,
            evidence_ids=EVIDENCE_IDS
        )

        audit_record = result.to_dict()
        results.append(audit_record)

        print("\nBOOTH status:", result.status)
        print("\nAudit record:")
        print(json.dumps(audit_record, indent=2, ensure_ascii=False))

    # Save the actual records generated by BOOTH.
    output_path = os.path.join(
        os.path.dirname(__file__),
        "audit_records.json"
    )

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False
        )

    print(f"\nAudit records saved to: {output_path}")


if __name__ == "__main__":
    main()
