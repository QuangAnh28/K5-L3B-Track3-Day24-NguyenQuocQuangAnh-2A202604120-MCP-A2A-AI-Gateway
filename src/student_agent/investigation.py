from datetime import datetime
from decimal import Decimal

from .fallback import insufficient_evidence_output


async def decide(case, order, ask, refs):
    """Collect the specialist records needed to decide this complaint."""
    oid = order["order_id"]
    output = insufficient_evidence_output(case["case_id"], reason="MISSING_SUPPORT")
    entities = output["affected_entities"]
    entities["order_ids"] = [oid]
    items = (await ask("order-agent", "get_order_items", order_id=oid))["items"]
    entities["item_ids"] = [row["item_id"] for row in items]
    entities["seller_ids"] = list(dict.fromkeys(row["seller_id"] for row in items))
    message = case["customer_message"].lower()
    if any(word in message for word in ("late", "promised", "shipping", "never received")):
        decision = await delivery(order, items, ask, output)
    else:
        decision = await billing(case, order, items, ask, output)
    if decision is None:
        return None
    issue, party, party_id, actions, lines, status = decision
    output["evidence_refs"] = list(dict.fromkeys(refs))
    output["assessment"] = {"primary_issue": issue, "confidence": 0.93, "case_status": status}
    output["root_cause_analysis"] = {
        "ranked_causes": [{"cause_code": issue.upper(), "rank": 1}],
        "responsible_parties": [{"party_type": party, "party_id": party_id}],
    }
    output["resolution_actions"] = actions
    output["financial_resolution"]["refund_lines"] = lines
    output["financial_resolution"]["recommended_refund_brl"] = float(
        sum(Decimal(str(row["amount_brl"])) for row in lines)
    )
    return output


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"))


def refund_line(reason, amount, entity):
    return {"reason_code": reason, "amount_brl": float(amount), "entity_id": entity}


async def billing(case, order, items, ask, output):
    oid = order["order_id"]
    rows = (await ask("payment-agent", "get_payments", order_id=oid))["payments"]
    paid = [p for p in rows if p["status"] == "captured"]
    output["affected_entities"]["payment_references"] = [p["payment_reference"] for p in paid]
    total = sum(money(p["payment_value"]) for p in paid)
    if total <= 0:
        return None
    status = order["order_status"]
    if status in {"canceled", "unavailable"}:
        refunds = (await ask("refund-agent", "get_refunds", order_id=oid))["refunds"]
        if refunds:
            policy = await ask("policy-agent", "get_policy", topic="refund_sla")
            if len(refunds) != 1:
                return None
            refund = refunds[0]
            if refund["status"] == "failed" and policy.get("failed_refund"):
                line = refund_line("FAILED_REFUND", money(refund["amount"]), refund["refund_id"])
                return (
                    "refund_failed",
                    "payment_provider",
                    None,
                    ["REISSUE_REFUND"],
                    [line],
                    "action_required",
                )
            received = datetime.fromisoformat(case["received_at"]).date()
            due = datetime.fromisoformat(refund["expected_by"]).date()
            if (
                refund["status"] == "pending"
                and received <= due
                and policy.get("pending_within_sla")
            ):
                return "refund_pending", "platform", None, ["INFORM_REFUND_ETA"], [], "no_action"
            return None
        policy = await ask("policy-agent", "get_policy", topic="refund")
        if not policy.get("canceled_or_unavailable_after_payment"):
            return None
        issue = f"{status}_order_paid"
        party = "seller" if status == "unavailable" else "platform"
        sellers = output["affected_entities"]["seller_ids"]
        owner = sellers[0] if party == "seller" and len(sellers) == 1 else None
        return (
            issue,
            party,
            owner,
            ["ISSUE_FULL_REFUND"],
            [refund_line(issue.upper(), total, oid)],
            "action_required",
        )

    policy = await ask("policy-agent", "get_policy", topic="payments")
    seen = set()
    lines = []
    for payment in paid:
        key = payment.get("authorization_id"), money(payment["payment_value"])
        if key[0] and key in seen and policy.get("duplicate_capture"):
            lines.append(refund_line("DUPLICATE_CAPTURE", key[1], payment["payment_reference"]))
        seen.add(key)
    if lines:
        return (
            "duplicate_charge",
            "payment_provider",
            None,
            ["REFUND_DUPLICATE"],
            lines,
            "action_required",
        )
    if not items:
        return None
    expected = sum(money(row["price"]) + money(row["freight_value"]) for row in items)
    if total > expected and policy.get("overcharge"):
        return (
            "payment_mismatch",
            "payment_provider",
            None,
            ["REFUND_DIFFERENCE"],
            [refund_line("OVERCHARGE", total - expected, oid)],
            "action_required",
        )
    if total == expected and len(paid) > 1 and policy.get("split_payment"):
        return "valid_split_payment", "unknown", None, ["EXPLAIN_SPLIT_PAYMENT"], [], "no_action"
    return None


async def delivery(order, items, ask, output):
    oid = order["order_id"]
    ship = await ask("shipment-agent", "get_shipment", order_id=oid)
    if not ship.get("delivered_at") or not order.get("order_estimated_delivery_date"):
        return None
    output["affected_entities"]["shipment_ids"] = [ship["shipment_id"]]
    delivered = datetime.fromisoformat(ship["delivered_at"])
    recorded = order.get("order_delivered_customer_date")
    if recorded and datetime.fromisoformat(recorded) != delivered:
        sources = await ask("policy-agent", "get_policy", topic="data_sources")
        if "shipment" not in sources.get("delivery_date", "").lower():
            return None
        output["data_conflicts"].append(
            {
                "field": "delivered_at",
                "sources": ["order", "shipment"],
                "selected_source": "shipment",
                "resolution_code": "CARRIER_TRACKING_AUTHORITATIVE",
            }
        )
    policy = await ask("policy-agent", "get_policy", topic="late_delivery")
    if not policy.get("definition"):
        return None
    due = datetime.fromisoformat(order["order_estimated_delivery_date"])
    if delivered.date() <= due.date():
        return "unsupported_claim", "unknown", None, ["EXPLAIN_DELIVERY_RECORD"], [], "no_action"
    if not items or not ship.get("handed_to_carrier_at") or not policy.get("compensation"):
        return None
    if not all(row.get("shipping_limit_date") for row in items):
        return None
    latest = max(datetime.fromisoformat(row["shipping_limit_date"]) for row in items)
    if datetime.fromisoformat(ship["handed_to_carrier_at"]) > latest:
        issue, party = "late_delivery_seller", "seller"
        sellers = output["affected_entities"]["seller_ids"]
        owner = sellers[0] if len(sellers) == 1 else None
    else:
        issue, party, owner = "late_delivery_logistics", "logistics_provider", ship["carrier_id"]
    amount = sum(money(row["freight_value"]) for row in items)
    return (
        issue,
        party,
        owner,
        ["REFUND_FREIGHT"],
        [refund_line("LATE_DELIVERY_FREIGHT", amount, oid)],
        "action_required",
    )
