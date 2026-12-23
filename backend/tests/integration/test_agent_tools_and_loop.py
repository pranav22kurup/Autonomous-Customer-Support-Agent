from sqlalchemy import func, select

from app.agents.llm.base import (
    LLMRateLimitError,
    LLMResponse,
    LLMTimeoutError,
    ToolCallRequest,
)
from app.agents.llm.fake import FakeLLMProvider
from app.agents.runner import AgentRunner
from app.core.logging import redact_sensitive_data
from app.models.agent import AgentExecutionLog
from app.models.enums import AgentActionType, AgentRunStatus, ExecutionStatus, SenderType, TicketStatus
from app.models.order import Refund, ReplacementRequest
from app.models.ticket import Ticket, TicketMessage
from tests.conftest import create_customer, create_order


def _make_ticket(db, cust, order, msg: str) -> Ticket:
    t = Ticket(
        ticket_number=f"TKT-T-{abs(hash(msg)) % 90000}",
        customer_id=cust.id,
        order_id=order.id if order else None,
        subject="Integration test ticket",
        status=TicketStatus.OPEN,
    )
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, sender_type=SenderType.CUSTOMER, message=msg))
    db.commit()
    return t


def test_end_to_end_auto_refund_and_replacement(db):
    cust = create_customer(db)
    ord_refund = create_order(db, cust, order_number="ORD-INT-1", amount="65.00")
    t1 = _make_ticket(db, cust, ord_refund, f"Please refund $65.00 for {ord_refund.order_number}.")
    run1 = AgentRunner(db, FakeLLMProvider()).run_ticket(t1.id)
    assert run1.run_status == AgentRunStatus.COMPLETED
    assert db.get(Ticket, t1.id).status == TicketStatus.RESOLVED
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == ord_refund.id)) == 1

    ord_rep = create_order(db, cust, order_number="ORD-INT-2", amount="80.00")
    t2 = _make_ticket(db, cust, ord_rep, f"Item arrived damaged on {ord_rep.order_number}, please send a replacement.")
    run2 = AgentRunner(db, FakeLLMProvider()).run_ticket(t2.id)
    assert run2.run_status == AgentRunStatus.COMPLETED
    assert db.scalar(select(func.count(ReplacementRequest.id)).where(ReplacementRequest.order_id == ord_rep.id)) == 1


def test_retry_on_rate_limit_and_timeout(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-INT-3", amount="30.00")
    t = _make_ticket(db, cust, order, f"Status for {order.order_number}?")

    scripted = FakeLLMProvider(
        script=[
            LLMRateLimitError("429 simulated"),
            LLMTimeoutError("timeout simulated"),
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="reply_ok",
                        name="reply_to_customer",
                        arguments={"ticket_id": t.id, "response_message": "Your order is delivered."},
                    )
                ],
                total_tokens=40,
            ),
            LLMResponse(content="Done after retries.", total_tokens=20),
        ]
    )
    run = AgentRunner(db, scripted, retry_base_delay_seconds=0.0, max_retries=3).run_ticket(t.id)
    assert run.run_status == AgentRunStatus.COMPLETED
    retry_logs = list(
        db.scalars(
            select(AgentExecutionLog).where(
                AgentExecutionLog.agent_run_id == run.id,
                AgentExecutionLog.action_type == AgentActionType.RETRY,
            )
        ).all()
    )
    assert len(retry_logs) == 2


def test_repeated_tool_calls_and_max_steps_enforced(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-INT-4", amount="30.00")
    t = _make_ticket(db, cust, order, f"Check {order.order_number}")

    loop_call = LLMResponse(
        tool_calls=[ToolCallRequest(id="loop", name="get_order", arguments={"order_number": order.order_number})],
        total_tokens=25,
    )
    run = AgentRunner(
        db, FakeLLMProvider(script=[loop_call] * 10), max_steps=4, max_repeated_tool_calls=2
    ).run_ticket(t.id)
    assert run.run_status == AgentRunStatus.MAX_STEPS_REACHED
    assert db.get(Ticket, t.id).status == TicketStatus.ESCALATED

    blocked_logs = list(
        db.scalars(
            select(AgentExecutionLog).where(
                AgentExecutionLog.agent_run_id == run.id,
                AgentExecutionLog.action_type == AgentActionType.SECURITY_EVENT,
                AgentExecutionLog.execution_status == ExecutionStatus.REJECTED,
            )
        ).all()
    )
    assert len(blocked_logs) >= 1


def test_secret_redaction_helper():
    raw = {"api_key": "gsk_supersecret123456789", "nested": {"password": "pw", "safe": "ok"}}
    clean = redact_sensitive_data(raw)
    assert clean["api_key"] == "[REDACTED]"
    assert clean["nested"]["password"] == "[REDACTED]"
    assert clean["nested"]["safe"] == "ok"
