"""Run with python -m pytest advanced/ after installing the advanced extra."""

import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from mcp import Client

from .review import ROOT, URI, build_review


def test_review_protocol(tmp_path):
    cid = "BONUS_TEST"
    ref = "ev_" + "a" * 24
    record = {
        "case_id": cid,
        "assessment": {"primary_issue": "insufficient_evidence"},
        "financial_resolution": {"recommended_refund_brl": 0, "refund_lines": []},
        "root_cause_analysis": {"responsible_parties": []},
        "data_conflicts": [],
        "evidence_refs": [ref, ref + "b"],
    }
    (tmp_path / "outputs").mkdir()
    (tmp_path / "traces").mkdir()
    original = json.dumps(record)
    path = tmp_path / f"outputs/{cid}.json"
    path.write_text(original)
    event = {
        "case_id": cid,
        "event_type": "tool_result_consumed",
        "actor": "order-agent",
        "occurred_at": "2018-01-01T00:00:00Z",
        "evidence_refs": [ref],
    }
    (tmp_path / "traces/trace.jsonl").write_text(json.dumps(event))

    async def scenario():
        async with Client(build_review(tmp_path)) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert tools["review_case"].meta["ui"]["resourceUri"] == URI
            assert tools["flag_case"].meta["ui"]["visibility"] == ["app"]
            resource = (await c.read_resource(URI)).contents[0]
            assert resource.mime_type == "text/html;profile=mcp-app"
            assert "ui/initialize" in resource.text
            assert (await c.call_tool("list_cases")).structured_content["cases"] == [cid]
            result = await c.call_tool("review_case", {"case_id": cid})
            assert cid in result.content[0].text
            assert result.structured_content["evidence_refs"] == [
                {"ref": ref, "agents": ["order-agent"]},
                {"ref": ref + "b", "agents": []},
            ]
            assert (await c.call_tool("review_case", {"case_id": "../secrets"})).is_error
            params = {"case_id": cid, "reason_code": "bad"}
            assert (await c.call_tool("flag_case", params)).is_error
            params["reason_code"] = "REVIEW_NEEDED"
            for _ in range(2):
                assert not (await c.call_tool("flag_case", params)).is_error
            assert (await c.call_tool("list_flagged")).structured_content["flags"] == [params]

    asyncio.run(scenario())
    assert path.read_text() == original
    assert len((tmp_path / "review/flags.jsonl").read_text().splitlines()) == 1


def test_agui_state_order_chat_and_failure(tmp_path):
    pytest.importorskip("ag_ui")
    from ag_ui.core import RunAgentInput

    from .live import stream

    cid = "BONUS_TEST"
    shutil.copytree(ROOT / "contracts/schemas", tmp_path / "contracts/schemas")
    (tmp_path / "inputs").mkdir()
    (tmp_path / f"inputs/{cid}.json").write_text(
        json.dumps(
            {
                "case_id": cid,
                "customer_id": "customer",
                "referenced_order_ids": ["order"],
                "customer_message": "My order was canceled but I paid.",
            }
        )
    )
    calls = []

    class MockGateway:
        stats = SimpleNamespace(retries=0)

        async def call(self, tool_name, **args):
            calls.append(tool_name)
            data = {
                "get_order": {
                    "order_id": "order",
                    "customer_id": "customer",
                    "order_status": "canceled",
                },
                "get_order_items": {"items": []},
                "get_payments": {
                    "payments": [
                        {"payment_reference": "p1", "status": "captured", "payment_value": 42}
                    ]
                },
                "get_refunds": {"refunds": []},
                "get_policy": {"canceled_or_unavailable_after_payment": "refund in full"},
            }
            return {
                "evidence_ref": f"ev_TEST_{len(calls):020d}",
                "domain": tool_name[4:],
                "data": data[tool_name],
            }

    @asynccontextmanager
    async def factory(root):
        yield MockGateway()

    threads = {}

    async def collect(mode="investigate", **kwargs):
        request = RunAgentInput(
            threadId="thread",
            runId="run",
            state={"case_id": cid},
            messages=[{"id": "q", "role": "user", "content": "hoàn bao nhiêu?"}],
            forwardedProps={"mode": mode},
            tools=[],
            context=[],
        )
        return [
            json.loads(chunk.removeprefix("data: "))
            async for chunk in stream(request, threads, tmp_path, factory, **kwargs)
        ]

    events = asyncio.run(collect())
    assert events[0]["type"] == "RUN_STARTED" and events[-1]["type"] == "RUN_FINISHED"
    steps, tools, messages = {}, {}, {}
    for event in events:
        kind = event["type"]
        if kind.startswith("STEP_"):
            steps.setdefault(event["stepName"], []).append(kind)
        elif kind.startswith("TOOL_CALL_"):
            tools.setdefault(event["toolCallId"], []).append(kind)
            if kind == "TOOL_CALL_RESULT":
                assert set(json.loads(event["content"])) == {
                    "evidence_ref",
                    "found",
                    "domain",
                    "retries",
                }
        elif kind.startswith("TEXT_MESSAGE_"):
            messages.setdefault(event["messageId"], []).append(kind)
        elif kind == "STATE_SNAPSHOT":
            state = event["snapshot"]
        elif kind == "STATE_DELTA":
            for patch in event["delta"]:
                if patch["op"] == "add":
                    assert patch["path"] == "/timeline/-"
                    state["timeline"].append(patch["value"])
                else:
                    assert patch["op"] == "replace"
                    state[patch["path"][1:]] = patch["value"]
    assert len(tools) == len(calls) == 5
    assert steps and all(seq == ["STEP_STARTED", "STEP_FINISHED"] for seq in steps.values())
    assert all(
        seq == ["TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "TOOL_CALL_RESULT"]
        for seq in tools.values()
    )
    assert list(messages.values()) == [
        ["TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END"]
    ]
    assert state["status"] == "done" and state["output"]["case_id"] == cid
    assert {t["event_type"] for t in state["timeline"]} >= {
        "case_received",
        "task_assigned",
        "tool_result_consumed",
        "handoff",
        "verification_completed",
        "case_finalized",
    }
    chat = asyncio.run(collect("chat"))
    assert chat[0]["type"] == "RUN_STARTED" and chat[-1]["type"] == "RUN_FINISHED"
    assert any("42.00 BRL" in e.get("delta", "") for e in chat)
    assert len(calls) == 5

    async def broken(*args):
        raise NotImplementedError("private diagnostic")

    error = asyncio.run(collect(solver=broken))
    assert error[-1]["type"] == "RUN_ERROR"
    assert sum(e["type"] in {"RUN_ERROR", "RUN_FINISHED"} for e in error) == 1
    assert "private diagnostic" not in str(error)
