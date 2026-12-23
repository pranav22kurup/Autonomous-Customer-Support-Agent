import time

from sqlalchemy import select

from app.agents.llm.base import LLMResponse, ToolCallRequest
from app.agents.llm.fake import FakeLLMProvider
from app.agents.llm.gemini import _strip_unsupported_schema_keys
from app.agents.runner import AgentRunner
from app.models.agent import AgentExecutionLog
from app.models.enums import (
    AgentActionType,
    AgentRunStatus,
    ExecutionStatus,
    OrderStatus,
    SenderType,
    ShipmentStatus,
    TicketStatus,
)
from app.models.order import Shipment
from app.models.ticket import Ticket, TicketMessage
from app.tools.registry import get_tool_schemas
from tests.conftest import create_customer, create_order


def _auth_header(client, role: str, customer_id: str | None = None) -> dict[str, str]:
    payload = {"role": role}
    if customer_id:
        payload["customer_id"] = customer_id
    resp = client.post("/api/auth/token", json=payload)
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_and_process(client, hdrs: dict[str, str], order_number: str | None, subject: str, message: str):
    body = {"subject": subject, "message": message, "priority": "MEDIUM"}
    if order_number:
        body["order_number"] = order_number
    created = client.post("/api/tickets", headers=hdrs, json=body)
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    proc = client.post(f"/api/tickets/{tid}/process", headers=hdrs)
    assert proc.status_code == 200, proc.text
    ticket = client.get(f"/api/tickets/{tid}", headers=hdrs).json()
    run = client.get(f"/api/agent-runs/{proc.json()['id']}", headers=hdrs).json()
    return ticket, run


def test_all_seven_tools_end_to_end_via_http_api(client, db):
    cust = create_customer(db, name="Nina Ops", email="nina.ckpt2@example.com")
    db.commit()
    hdrs = _auth_header(client, "customer", cust.id)

    # 1. Refund <= $100 (lookup_customer, get_order, issue_refund, reply_to_customer)
    ord_ref = create_order(db, cust, order_number="ORD-C2-REF", amount="72.50")
    t_ref, r_ref = _create_and_process(
        client, hdrs, ord_ref.order_number, "Refund request", f"Please refund $72.50 for {ord_ref.order_number}."
    )
    assert t_ref["status"] == "RESOLVED"
    assert r_ref["run_status"] == "COMPLETED"
    ref_tools = {l["tool_name"] for l in r_ref["logs"] if l["action_type"] == "TOOL_CALL"}
    assert {"lookup_customer", "get_order", "issue_refund", "reply_to_customer"}.issubset(ref_tools)

    # 2. Replacement (send_replacement)
    ord_rep = create_order(db, cust, order_number="ORD-C2-REP", amount="65.00")
    t_rep, r_rep = _create_and_process(
        client, hdrs, ord_rep.order_number, "Damaged item", f"My item arrived broken in {ord_rep.order_number}, please replace it."
    )
    assert t_rep["status"] == "RESOLVED"
    rep_tools = {l["tool_name"] for l in r_rep["logs"] if l["action_type"] == "TOOL_CALL"}
    assert "send_replacement" in rep_tools
    assert "reply_to_customer" in rep_tools

    # 3. Partially shipped tracking (track_shipment with 2 shipments)
    ord_part = create_order(
        db, cust, order_number="ORD-C2-PART", amount="110.00", order_status=OrderStatus.PARTIALLY_SHIPPED, delivery_days_ago=None
    )
    db.add(
        Shipment(
            order_id=ord_part.id,
            tracking_number="TRK-ORD-C2-PART-2",
            carrier="UPS",
            shipment_status=ShipmentStatus.IN_TRANSIT,
            shipped_items_summary="1x Backordered Item",
        )
    )
    db.commit()
    t_trk, r_trk = _create_and_process(
        client, hdrs, ord_part.order_number, "Where is the rest?", f"Can you track shipments for {ord_part.order_number}?"
    )
    assert t_trk["status"] == "RESOLVED"
    trk_tools = {l["tool_name"] for l in r_trk["logs"] if l["action_type"] == "TOOL_CALL"}
    assert "track_shipment" in trk_tools
    last_agent_msg = [m for m in t_trk["messages"] if m["sender_type"] == "AGENT"][-1]["message"]
    assert "TRK-ORD-C2-PART-2" in last_agent_msg and "UPS" in last_agent_msg

    # 4. Fraud escalation (escalate_to_human)
    ord_fr = create_order(db, cust, order_number="ORD-C2-FRAUD", amount="88.00", fraud_flag=True)
    t_fr, r_fr = _create_and_process(
        client, hdrs, ord_fr.order_number, "Refund order", f"Refund $88.00 for {ord_fr.order_number}."
    )
    assert t_fr["status"] == "ESCALATED"
    assert r_fr["run_status"] == "ESCALATED"
    fr_tools = {l["tool_name"] for l in r_fr["logs"] if l["action_type"] == "TOOL_CALL"}
    assert "escalate_to_human" in fr_tools
    assert "issue_refund" not in fr_tools

    # 5. Nonexistent order -> no fabrication
    t_miss, _ = _create_and_process(
        client, hdrs, None, "Order check", "Please check status of order ORD-404404."
    )
    assert t_miss["status"] == "RESOLVED"
    miss_reply = [m for m in t_miss["messages"] if m["sender_type"] == "AGENT"][-1]["message"].lower()
    assert "could not find" in miss_reply

    # 6. Full observability fields present on agent run trace
    required_run_keys = {
        "id", "ticket_id", "run_status", "model_provider", "model_name",
        "current_step", "max_steps", "started_at", "completed_at",
        "total_tokens", "estimated_cost", "execution_time_ms", "logs",
    }
    assert required_run_keys.issubset(r_ref.keys())
    assert r_ref["model_provider"] == "fake"
    assert r_ref["total_tokens"] > 0
    assert r_ref["completed_at"] is not None
    required_log_keys = {
        "step_number", "action_type", "tool_name", "input_data", "output_data",
        "execution_status", "error_message", "tokens_used", "execution_time_ms", "created_at",
    }
    assert all(required_log_keys.issubset(entry.keys()) for entry in r_ref["logs"])


def test_gemini_schema_cleaner_strips_unsupported_keys_for_all_tools():
    forbidden = {"additionalProperties", "title", "$defs", "default", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength", "pattern"}

    def _walk(node):
        if isinstance(node, dict):
            bad = forbidden.intersection(node.keys())
            assert not bad, f"Found forbidden Gemini schema keys: {bad}"
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    schemas = get_tool_schemas()
    assert len(schemas) == 7
    for s in schemas:
        cleaned = _strip_unsupported_schema_keys(s["parameters"])
        _walk(cleaned)


def test_agent_wall_clock_timeout_escalates_safely(db):
    cust = create_customer(db, email="timeout.c2@example.com")
    order = create_order(db, cust, order_number="ORD-C2-TO", amount="40.00")
    t = Ticket(ticket_number="TKT-C2-TO", customer_id=cust.id, order_id=order.id, subject="Slow run", status=TicketStatus.OPEN)
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, sender_type=SenderType.CUSTOMER, message=f"Check {order.order_number}"))
    db.commit()

    scripted = FakeLLMProvider(
        script=[
            LLMResponse(tool_calls=[ToolCallRequest(id="c1", name="lookup_customer", arguments={})], total_tokens=20),
            LLMResponse(tool_calls=[ToolCallRequest(id="c2", name="get_order", arguments={"order_number": order.order_number})], total_tokens=20),
        ]
    )
    run = AgentRunner(
        db,
        scripted,
        max_steps=5,
        max_execution_seconds=0.05,
        call_delay_seconds=0.08,
    ).run_ticket(t.id)
    assert run.run_status == AgentRunStatus.FAILED
    assert "timeout" in (run.error_message or "").lower()
    assert db.get(Ticket, t.id).status == TicketStatus.ESCALATED
    err_logs = list(
        db.scalars(
            select(AgentExecutionLog).where(
                AgentExecutionLog.agent_run_id == run.id,
                AgentExecutionLog.action_type == AgentActionType.ERROR,
                AgentExecutionLog.execution_status == ExecutionStatus.FAILED,
            )
        ).all()
    )
    assert len(err_logs) == 1


def test_malformed_non_dict_args_and_llm_call_delay(db):
    cust = create_customer(db, email="delay.c2@example.com")
    order = create_order(db, cust, order_number="ORD-C2-DEL", amount="40.00")
    t = Ticket(ticket_number="TKT-C2-DEL", customer_id=cust.id, order_id=order.id, subject="Malformed args", status=TicketStatus.OPEN)
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, sender_type=SenderType.CUSTOMER, message=f"Help with {order.order_number}"))
    db.commit()

    scripted = FakeLLMProvider(
        script=[
            LLMResponse(
                tool_calls=[ToolCallRequest(id="bad", name="get_order", arguments="not-a-json-object")],
                total_tokens=25,
            ),
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="fix",
                        name="reply_to_customer",
                        arguments={"ticket_id": t.id, "response_message": "Recovered cleanly."},
                    )
                ],
                total_tokens=25,
            ),
            LLMResponse(content="Resolved.", total_tokens=15),
        ]
    )
    t0 = time.perf_counter()
    run = AgentRunner(db, scripted, call_delay_seconds=0.05).run_ticket(t.id)
    elapsed = time.perf_counter() - t0
    assert run.run_status == AgentRunStatus.COMPLETED
    # 3 LLM calls -> 2 inter-call sleeps of 0.05s each
    assert elapsed >= 0.09
    bad_logs = list(
        db.scalars(
            select(AgentExecutionLog).where(
                AgentExecutionLog.agent_run_id == run.id,
                AgentExecutionLog.tool_name == "get_order",
                AgentExecutionLog.execution_status == ExecutionStatus.FAILED,
            )
        ).all()
    )
    assert len(bad_logs) == 1
