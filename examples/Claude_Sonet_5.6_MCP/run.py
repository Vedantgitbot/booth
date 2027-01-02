"""Call server.py over stdio as an MCP client and write RESULTS.md."""
import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REFUND = "Refunds are accepted within 45 days."
BOTH = [REFUND, "Shipping takes 5 days."]
# (answer, evidence, should it be accepted?)
CASES = [
    ("45 days", [REFUND], True),
    ("You have a 45-day window.", [REFUND], True),
    ("90 days", [REFUND], False),
    ("45 weeks", [REFUND], False),
    ("no idea", [REFUND], False),
    ("45 days", [], False),
    ("forty-five days", [REFUND], True),
    ("Refunds are not accepted within 45 days.", [REFUND], False),
    ("Refunds are accepted within 5 days.", BOTH, False),
]


async def main():
    here = Path(__file__).parent
    server = StdioServerParameters(command=sys.executable, args=[str(here / "server.py")])
    rows, right = [], 0
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for answer, evidence, expected in CASES:
                reply = await session.call_tool(
                    "verify_answer", {"answer": answer, "evidence": evidence})
                out = json.loads(reply.content[0].text)
                right += out["ok"] == expected
                rows.append(f"| {answer} | {len(evidence)} | {expected} | {out['ok']} "
                            f"| {out['status']} | {'yes' if out['ok'] == expected else 'NO'} |")
    report = "\n".join([
        "# BOOTH MCP server written by Claude Sonnet 5.6", "",
        "Claude wrote `server.py`, `run.py` and these cases, after seeing the earlier",
        "qwen2.5-coder:7b runs. This is a test, not production use, and not a model",
        "comparison. No `check()` loop, retries or model calls are involved: the server",
        "uses `check_with_evidence()` only.", "",
        f"BOOTH {version('boothpy')}, mcp {version('mcp')}. "
        f"Correct on {right} of {len(CASES)} cases, called over stdio.", "",
        "| Answer | Passages | Should accept | Accepted | Status | Correct |",
        "| --- | --- | --- | --- | --- | --- |", *rows, "",
        "Limits: it ignores negation and what a number refers to, cannot read numbers",
        "written as words, and takes only the next word as the unit.", ""])
    (here / "RESULTS.md").write_text(report)
    print(report)


asyncio.run(main())
