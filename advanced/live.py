"""Stream the existing solver through AG-UI and keep follow-up answers case-scoped."""

import asyncio
import json
import re
import unicodedata
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from ag_ui.core import Event
from ag_ui.encoder import EventEncoder
from pydantic import TypeAdapter

from student_agent.cases import CASE_ID_PATTERN
from student_agent.config import Settings
from student_agent.contracts import Contracts
from student_agent.mcp_gateway import connect_gateway
from student_agent.resilience import GatewayError, ResilientGateway
from student_agent.trace import TraceWriter
from student_agent.workflow import solve_case

from .review import ROOT

EVENT = TypeAdapter(Event)


@asynccontextmanager
async def gateway_for(root):
    cfg = Settings.load(root)
    async with connect_gateway(
        cfg.mcp_endpoint, cfg.team_api_key, Contracts(root / "contracts/schemas")
    ) as gateway:
        yield ResilientGateway(gateway)


class LiveGateway:
    def __init__(self, gateway, emit):
        self.inner = gateway
        self.emit = emit

    async def call(self, tool_name, *, case_id, **args):
        call_id = uuid4().hex
        retries = self.inner.stats.retries
        self.emit("TOOL_CALL_START", toolCallId=call_id, toolCallName=tool_name)
        self.emit(
            "TOOL_CALL_ARGS", toolCallId=call_id, delta=json.dumps({"case_id": case_id, **args})
        )
        self.emit("TOOL_CALL_END", toolCallId=call_id)
        summary = {"error": "Source unavailable"}
        try:
            evidence = await self.inner.call(tool_name, case_id=case_id, **args)
            summary = {
                "evidence_ref": evidence["evidence_ref"],
                "domain": evidence["domain"],
                "found": evidence["data"].get("found", True),
            }
            return evidence
        finally:
            summary["retries"] = self.inner.stats.retries - retries
            self.emit(
                "TOOL_CALL_RESULT",
                toolCallId=call_id,
                messageId=uuid4().hex,
                role="tool",
                content=json.dumps(summary),
            )


class LiveTrace:
    def __init__(self, root, emit):
        self.contracts = Contracts(root / "contracts/schemas")
        self.writer = TraceWriter(root / "traces/agui-trace.jsonl", self.contracts)
        self.emit_event = emit
        self.steps = {}

    def emit(self, **kwargs):
        event = self.writer.emit(**kwargs)
        kind = event["event_type"]
        if kind == "task_assigned":
            actor = event["target"]
            name = actor + " / " + event["decision_code"]
            self.steps[actor] = name
            self.emit_event("STEP_STARTED", stepName=name)
        self.emit_event("STATE_DELTA", delta=[{"op": "add", "path": "/timeline/-", "value": event}])
        if kind in {"handoff", "verification_completed"}:
            self.close(event["actor"])

    def close(self, actor):
        if name := self.steps.pop(actor, None):
            self.emit_event("STEP_FINISHED", stepName=name)


def reply(output, question):
    normalized = unicodedata.normalize("NFKD", question.casefold().replace("đ", "d"))
    words = "".join(c for c in normalized if not unicodedata.combining(c))
    if re.search(r"bang chung|evidence|chung cu", words):
        return "Bằng chứng: " + ", ".join(output["evidence_refs"])
    if re.search(r"trach nhiem|responsib", words):
        parties = output["root_cause_analysis"]["responsible_parties"]
        return "Bên chịu trách nhiệm: " + ", ".join(p["party_type"] for p in parties)
    if re.search(r"hoan|tien|refund|bao nhieu", words):
        amount = output["financial_resolution"]["recommended_refund_brl"]
        return f"Số tiền hoàn đề xuất: {amount:.2f} BRL."
    return "Kết quả hiện có cho biết số tiền hoàn, bên chịu trách nhiệm và các bằng chứng."


async def stream(request, threads, root=ROOT, factory=gateway_for, solver=solve_case):
    queue = asyncio.Queue()
    encoder = EventEncoder()

    def emit(kind, **fields):
        queue.put_nowait(encoder.encode(EVENT.validate_python({"type": kind, **fields})))

    async def run():
        thread, run_id = request.thread_id, request.run_id
        emit("RUN_STARTED", threadId=thread, runId=run_id)
        trace = None
        try:
            if (request.forwarded_props or {}).get("mode") == "chat":
                output = threads.get(thread)
                if output is None or not request.messages or request.messages[-1].role != "user":
                    raise ValueError("missing investigation")
                answer = reply(output, request.messages[-1].content)
            else:
                threads.pop(thread, None)
                cid = request.state.get("case_id", "")
                if not CASE_ID_PATTERN.fullmatch(cid):
                    raise ValueError("invalid case")
                case = json.loads((root / "inputs" / f"{cid}.json").read_text(encoding="utf-8"))
                emit(
                    "STATE_SNAPSHOT", snapshot={"timeline": [], "output": None, "status": "running"}
                )
                trace = LiveTrace(root, emit)
                trace.emit(case_id=cid, event_type="case_received", actor="coordinator")
                async with factory(root) as raw:
                    output = await solver(case, LiveGateway(raw, emit), trace)
                trace.emit(case_id=cid, event_type="case_finalized", actor="coordinator")
                emit(
                    "STATE_DELTA",
                    delta=[
                        {"op": "replace", "path": "/output", "value": output},
                        {"op": "replace", "path": "/status", "value": "done"},
                    ],
                )
                threads[thread] = output
                answer = f"{cid} · {output['assessment']['primary_issue']}. " + reply(
                    output, "refund"
                )
            mid = uuid4().hex
            emit("TEXT_MESSAGE_START", messageId=mid, role="assistant")
            emit("TEXT_MESSAGE_CONTENT", messageId=mid, delta=answer)
            emit("TEXT_MESSAGE_END", messageId=mid)
            emit("RUN_FINISHED", threadId=thread, runId=run_id)
        except Exception as exc:
            if trace:
                for actor in list(trace.steps):
                    trace.close(actor)
            message = (
                "Gateway không trả được chứng cứ."
                if isinstance(exc, GatewayError)
                else (
                    "Điều tra chưa hoàn tất. Kiểm tra case, phiên chat và mock server."
                )
            )
            emit("RUN_ERROR", message=message)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    try:
        while (chunk := await queue.get()) is not None:
            yield chunk
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
