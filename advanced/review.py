"""MCP Apps server for reviewing finalized cases. Run with python -m advanced.review."""

import json
import re
from pathlib import Path
from threading import Lock

from mcp.server import MCPServer
from mcp.server.apps import Apps
from mcp.types import CallToolResult, TextContent

from student_agent.cases import CASE_ID_PATTERN

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
URI = "ui://case-review/review.html"


def build_review(root=ROOT):
    apps = Apps()
    apps.add_html_resource(URI, (HERE / "review.html").read_text(encoding="utf-8"))
    flags = root / "review/flags.jsonl"
    lock = Lock()

    def rows(path):
        if path.exists():
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    yield json.loads(line)

    def output_path(case_id):
        if not CASE_ID_PATTERN.fullmatch(case_id):
            raise ValueError("Invalid case ID")
        path = root / "outputs" / f"{case_id}.json"
        if not path.is_file():
            raise ValueError("Unknown case")
        return path

    @apps.tool(resource_uri=URI)
    def review_case(case_id: str) -> CallToolResult:
        """Review the decision, money, evidence ownership and timeline."""
        out = json.loads(output_path(case_id).read_text(encoding="utf-8"))
        timeline = []
        consumers = {}
        for event in rows(root / "traces/trace.jsonl"):
            if event["case_id"] != case_id:
                continue
            timeline.append(
                {
                    k: event[k]
                    for k in ("occurred_at", "actor", "event_type", "decision_code")
                    if k in event
                }
            )
            if event["event_type"] == "tool_result_consumed":
                for ref in event.get("evidence_refs", []):
                    consumers.setdefault(ref, set()).add(event["actor"])
        result = {
            k: out[k] for k in ("case_id", "assessment", "financial_resolution", "data_conflicts")
        }
        result["responsible_parties"] = out["root_cause_analysis"]["responsible_parties"]
        result["timeline"] = timeline
        result["evidence_refs"] = [
            {"ref": ref, "agents": sorted(consumers.get(ref, []))} for ref in out["evidence_refs"]
        ]
        summary = (
            f"{case_id}: {out['assessment']['primary_issue']}, "
            f"{out['financial_resolution']['recommended_refund_brl']} BRL."
        )
        return CallToolResult(
            content=[TextContent(type="text", text=summary)], structured_content=result
        )

    @apps.tool(resource_uri=URI, visibility=["app"])
    def flag_case(case_id: str, reason_code: str) -> dict[str, str]:
        """Flag an existing case for human review."""
        output_path(case_id)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,79}", reason_code):
            raise ValueError("Invalid reason code")
        flag = {"case_id": case_id, "reason_code": reason_code}
        with lock:
            if flag not in rows(flags):
                flags.parent.mkdir(parents=True, exist_ok=True)
                with flags.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(flag) + "\n")
        return flag

    server = MCPServer("case-review", extensions=[apps])

    @server.tool()
    def list_cases() -> dict[str, list[str]]:
        """List finalized cases."""
        return {
            "cases": sorted(
                p.stem
                for p in (root / "outputs").glob("*.json")
                if CASE_ID_PATTERN.fullmatch(p.stem)
            )
        }

    @server.tool()
    def list_flagged() -> dict[str, list[dict[str, str]]]:
        """List flags recorded by a reviewer."""
        with lock:
            return {"flags": list(rows(flags))}

    return server


if __name__ == "__main__":
    build_review().run()
