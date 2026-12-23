from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.agents.llm.fake import FakeLLMProvider
from app.agents.runner import AgentRunner
from app.core.exceptions import ConflictError, PolicyViolationError
from app.database.session import build_engine
from app.models.agent import AgentRun
from app.models.approval import ApprovalRequest
from app.models.enums import AgentRunStatus, ApprovalStatus, SenderType, TicketStatus
from app.models.order import Order, Refund
from app.models.ticket import Ticket, TicketMessage
from app.workflows.approval_workflow import ApprovalWorkflow
from tests.conftest import create_customer, create_order


def _create_high_value_paused_ticket(db, amount: str = "180.00"):
    cust = create_customer(db, email=f"appr.{amount}@example.com")
    order = create_order(db, cust, order_number=f"ORD-AP-{amount.replace('.', '')}", amount=amount)
    t = Ticket(
        ticket_number=f"TKT-AP-{amount.replace('.', '')}",
        customer_id=cust.id,
        order_id=order.id,
        subject="High value refund",
        status=TicketStatus.OPEN,
    )
    db.add(t)
    db.flush()
    db.add(
        TicketMessage(
            ticket_id=t.id,
            sender_type=SenderType.CUSTOMER,
            message=f"Please refund ${amount} for {order.order_number}.",
        )
    )
    db.commit()

    run = AgentRunner(db, FakeLLMProvider()).run_ticket(t.id)
    assert run.run_status == AgentRunStatus.PAUSED_FOR_APPROVAL
    approval = db.scalar(select(ApprovalRequest).where(ApprovalRequest.ticket_id == t.id))
    assert approval is not None and approval.approval_status == ApprovalStatus.PENDING
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 0
    return order, t, run, approval


def test_approval_survives_server_restart_and_double_approve_blocked(db_url, db, reviewer_principal):
    order, ticket, run, approval = _create_high_value_paused_ticket(db, "175.00")
    order_id, ticket_id, run_id, approval_id = order.id, ticket.id, run.id, approval.id

    # Simulate complete server restart: new SQLAlchemy engine & fresh session from disk
    restarted_engine = build_engine(db_url)
    RestartedSession = sessionmaker(bind=restarted_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        with RestartedSession() as rdb:
            wf = ApprovalWorkflow(rdb, FakeLLMProvider())
            done = wf.approve(approval_id, reviewer_principal, reviewer_notes="Verified defective item.")
            assert done.approval_status == ApprovalStatus.APPROVED

            # Double approval MUST be rejected with ConflictError
            with pytest.raises(ConflictError):
                wf.approve(approval_id, reviewer_principal, reviewer_notes="Retry approve")

        with RestartedSession() as verify_db:
            assert verify_db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order_id)) == 1
            assert verify_db.get(Ticket, ticket_id).status == TicketStatus.RESOLVED
            assert verify_db.get(AgentRun, run_id).run_status == AgentRunStatus.COMPLETED
            msgs = list(verify_db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket_id)).all())
            assert any("approved your refund" in m.message.lower() for m in msgs if m.sender_type == SenderType.AGENT)
    finally:
        restarted_engine.dispose()


def test_approval_edit_and_reject(db, reviewer_principal):
    order1, ticket1, _, approval1 = _create_high_value_paused_ticket(db, "180.00")
    wf = ApprovalWorkflow(db, FakeLLMProvider())
    edited = wf.edit(
        approval1.id,
        reviewer_principal,
        amount=Decimal("120.00"),
        reason="Partial restocking refund",
        reviewer_notes="Approved partial amount.",
        approve=True,
    )
    assert edited.approval_status == ApprovalStatus.EDITED_APPROVED
    refund = db.scalar(select(Refund).where(Refund.order_id == order1.id))
    assert refund is not None and refund.amount == Decimal("120.00")
    assert db.get(Ticket, ticket1.id).status == TicketStatus.RESOLVED

    order2, ticket2, _, approval2 = _create_high_value_paused_ticket(db, "160.00")
    rejected = wf.reject(approval2.id, reviewer_principal, reviewer_notes="Not eligible under return terms.")
    assert rejected.approval_status == ApprovalStatus.REJECTED
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order2.id)) == 0
    assert db.get(Ticket, ticket2.id).status == TicketStatus.RESOLVED


def test_approval_revalidates_policy_if_fraud_flag_set_later(db, reviewer_principal):
    order, ticket, _, approval = _create_high_value_paused_ticket(db, "150.00")
    # Simulate fraud engine flagging order WHILE waiting for reviewer
    order_db = db.get(Order, order.id)
    order_db.fraud_flag = True
    db.commit()

    wf = ApprovalWorkflow(db, FakeLLMProvider())
    with pytest.raises(PolicyViolationError):
        wf.approve(approval.id, reviewer_principal, reviewer_notes="Trying to approve")

    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 0
    assert db.get(ApprovalRequest, approval.id).approval_status == ApprovalStatus.REJECTED
