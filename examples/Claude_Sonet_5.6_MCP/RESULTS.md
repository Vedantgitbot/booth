# BOOTH MCP server written by Claude Sonnet 5.6

Claude wrote `server.py`, `run.py` and these cases, after seeing the earlier
qwen2.5-coder:7b runs. This is a test, not production use, and not a model
comparison. No `check()` loop, retries or model calls are involved: the server
uses `check_with_evidence()` only.

BOOTH 0.6.4, mcp 2.3.0. Correct on 6 of 9 cases, called over stdio.

| Answer | Passages | Should accept | Accepted | Status | Correct |
| --- | --- | --- | --- | --- | --- |
| 45 days | 1 | True | True | ACCEPTED | yes |
| You have a 45-day window. | 1 | True | True | ACCEPTED | yes |
| 90 days | 1 | False | False | BLOCKED | yes |
| 45 weeks | 1 | False | False | BLOCKED | yes |
| no idea | 1 | False | False | BLOCKED | yes |
| 45 days | 0 | False | False | UNCERTAIN | yes |
| forty-five days | 1 | True | False | BLOCKED | NO |
| Refunds are not accepted within 45 days. | 1 | False | True | ACCEPTED | NO |
| Refunds are accepted within 5 days. | 2 | False | True | ACCEPTED | NO |

Limits: it ignores negation and what a number refers to, cannot read numbers
written as words, and takes only the next word as the unit.
