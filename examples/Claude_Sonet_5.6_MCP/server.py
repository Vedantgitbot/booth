"""MCP server: check the numbers and units in an answer against evidence."""
import re

import booth
from mcp.server import MCPServer

mcp = MCPServer("booth-check")


def claims(text):
    """Return (number, following word) pairs, e.g. ("45", "day")."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    found = re.findall(r"(\d+(?:\.\d+)?)(?:[\s-]*([a-z%]+))?", text)
    return {(number, unit.rstrip("s")) for number, unit in found}


def compare(answer, evidence):
    """True only if every number, with its unit if given, is in the evidence."""
    stated = set().union(*(claims(passage) for passage in evidence))
    numbers = {number for number, _ in stated}
    wanted = claims(answer)
    return bool(wanted) and all(
        (number, unit) in stated if unit else number in numbers
        for number, unit in wanted)


@mcp.tool()
def verify_answer(answer: str, evidence: list[str]) -> dict:
    """Check an answer's numbers and units against evidence passages."""
    result = booth.check_with_evidence(answer, evidence, compare, comparator="number_unit")
    return {"ok": result.ok, "status": result.status, "reason": result.reason}


if __name__ == "__main__":
    mcp.run()
