# BOOTH + Local Qwen Evidence Audit Results

| Item | Value |
| --- | --- |
| Provider | Local inference using Hugging Face Transformers |
| Model | `Qwen/Qwen3-4B-Instruct-2507` |
| Date run | 2026-12-23 |
| BOOTH source commit | `0f2709e1daf9921d0f4ca3d3f4580ae884982373` |
| BOOTH function | `check_with_evidence()` |
| Comparator | `qwen3_4b_evidence_judge` |
| Python / OS | `3.14.4` / Windows |
| PyTorch | `2.14.1+cu126` |
| Transformers | `5.27.1` |
| Accelerate | `1.16.0` |
| Device | CPU |
| Runs | 1 full run of `run_example.py` |

## Results

| Case | Function | Status | Confidence | Notes |
| --- | --- | --- | --- | --- |
| Standard plan, purchased 10 days ago | `check_with_evidence()` | ACCEPTED | 1.0 | Answer correctly identifies the 30-day refund window. |
| Enterprise plan, after activation | `check_with_evidence()` | BLOCKED | 0.0 | Incorrect refund claim rejected; reason `EVIDENCE_DISAGREES`. |

Both cases behaved as expected (2/2).

## Audit Records

### 1. Accepted answer — Standard plan

```json
{
  "answer": "Yes, a customer can get a refund for a Standard plan purchased 10 days ago, as long as the refund is within the 30-day window.",
  "status": "ACCEPTED",
  "confidence": 1.0,
  "attempts": [],
  "ambiguous": false,
  "interpretations": [],
  "evidence_agreement": 1.0,
  "parsed": null,
  "n_attempts": 0,
  "ok": true,
  "all_parse_failed": false,
  "call_failed": false,
  "method": "evidence",
  "reason": null,
  "detail": null,
  "checker_failed": false,
  "comparator": "qwen3_4b_evidence_judge",
  "evidence_threshold": 0.7,
  "evidence_ids": [
    "POLICY-001",
    "POLICY-002"
  ],
  "evidence_count": 2
}
```

### 2. Blocked answer — Enterprise plan

```json
{
  "answer": "Yes, an Enterprise customer can get a refund after their plan has been activated.",
  "status": "BLOCKED",
  "confidence": 0.0,
  "attempts": [],
  "ambiguous": false,
  "interpretations": [],
  "evidence_agreement": 0.0,
  "parsed": null,
  "n_attempts": 0,
  "ok": false,
  "all_parse_failed": false,
  "call_failed": false,
  "method": "evidence",
  "reason": "EVIDENCE_DISAGREES",
  "detail": "score 0.0 below evidence_threshold 0.7",
  "checker_failed": false,
  "comparator": "qwen3_4b_evidence_judge",
  "evidence_threshold": 0.7,
  "evidence_ids": [
    "POLICY-001",
    "POLICY-002"
  ],
  "evidence_count": 2
}
```

## What worked well

- Local Qwen inference successfully generated answers without requiring an external API.
- The evidence comparator evaluated generated answers against the supplied policy evidence.
- The supported Standard plan refund answer was accepted.
- The deliberately incorrect Enterprise refund answer was blocked.
- `BoothResult.to_dict()` provided structured audit records containing the decision, confidence, comparator name, evidence IDs, and threshold.
- The example contains two scripted test cases. The evidence judge returned only 1.0 for the accepted case and 0.0 for the blocked case. The same Qwen model is used both to generate the answers and to evaluate them against the supplied evidence.

## Implementation details

- The same Qwen model is used for answer generation and evidence evaluation.
- The comparator returns a numeric score between 0.0 and 1.0.
- In these two scripted cases, the judge returned only 1.0 and 0.0.
- The evidence threshold is set to `0.7`.
- Evidence IDs are supplied explicitly to `check_with_evidence()`.
- Model inference runs on CPU.

## Reproducing

Run these commands from the repository root:

```powershell
# Install project and dependencies
pip install torch "transformers==5.27.1" accelerate

# Run the example
python examples/YashK2803_audit_record/run_example.py
```

The model is downloaded from Hugging Face on the first run and cached for subsequent runs.

