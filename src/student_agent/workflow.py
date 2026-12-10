"""Coordinate a case using only case-scoped specialist evidence."""

from __future__ import annotations

from decimal import Decimal

from .contracts import ContractError
from .fallback import insufficient_evidence_output
from .investigation import decide


async def solve_case(case, gateway, trace):
    cid = case["case_id"]
    refs = []
    ids = case["referenced_order_ids"]

    async def ask(actor, tool, **args):
        trace.emit(
            case_id=cid,
            event_type="task_assigned",
            actor="coordinator",
            target=actor,
            decision_code=tool.upper(),
        )
        evidence = await gateway.call(tool, case_id=cid, **args)
        ref = evidence["evidence_ref"]
        refs.append(ref)
        trace.emit(
            case_id=cid,
            event_type="tool_result_consumed",
            actor=actor,
            tool_name=tool,
            evidence_refs=[ref],
        )
        trace.emit(
            case_id=cid,
            event_type="handoff",
            actor=actor,
            target="coordinator",
            decision_code="SOURCE_RETURNED",
            evidence_refs=[ref],
        )
        return evidence["data"]

    reason = "ORDER_SCOPE_UNCLEAR"
    output = None
    if len(ids) == 1:
        oid = ids[0]
        order = await ask("order-agent", "get_order", order_id=oid)
        reason = "ORDER_UNCONFIRMED"
        if (
            order.get("found", True)
            and order.get("order_id") == oid
            and order.get("customer_id") == case["customer_id"]
        ):
            output = await decide(case, order, ask, refs)
            reason = "MISSING_SUPPORT"

    trace.emit(
        case_id=cid,
        event_type="task_assigned",
        actor="coordinator",
        target="verifier",
        decision_code="CHECK_OUTPUT",
    )
    if output is not None:
        finance = output["financial_resolution"]
        total = sum(Decimal(str(row["amount_brl"])) for row in finance["refund_lines"])
        assessment = output["assessment"]
        status = assessment["case_status"]
        try:
            trace.contracts.validate_output(output, cid)
            valid = (
                output["case_id"] == cid
                and bool(output["evidence_refs"])
                and set(output["evidence_refs"]) <= set(refs)
                and total == Decimal(str(finance["recommended_refund_brl"]))
                and (status != "no_action" or total == 0)
                and (status != "action_required" or output["resolution_actions"])
            )
        except ContractError:
            valid = False
        if not valid:
            output = None
            reason = "VERIFICATION_FAILED"
    if output is None:
        output = insufficient_evidence_output(cid, reason=reason, evidence_refs=refs)
    else:
        reason = "PASS"
    trace.emit(
        case_id=cid,
        event_type="verification_completed",
        actor="verifier",
        decision_code=reason,
        evidence_refs=output["evidence_refs"],
    )
    return output
