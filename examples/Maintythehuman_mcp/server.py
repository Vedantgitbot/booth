from mcp.server import MCPServer
import re, booth

mcp = MCPServer("booth-check")

@mcp.tool()
def verify_answer(answer: str, evidence: list[str]) -> dict:
    def compare_fn(answer, evidence):
        evidence_text = " ".join(evidence)
        answer_numbers = set(re.findall(r"\d+", answer))
        evidence_numbers = set(re.findall(r"\d+", evidence_text))
        if not answer_numbers:
            return False
        return answer_numbers.issubset(evidence_numbers)
    
    result = booth.check_with_evidence(answer, evidence, compare_fn)
    return {"ok": result.ok, "status": result.status, "reason": result.reason}

if __name__ == "__main__":
    mcp.run()
