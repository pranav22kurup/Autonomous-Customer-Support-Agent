import concurrent.futures
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.agents.llm.base import LLMConfigurationError
from app.agents.llm.fake import FakeLLMProvider
from app.agents.runner import AgentRunner
from app.core.exceptions import ConflictError, PolicyViolationError
from app.database.session import build_engine
from app.models.agent import AgentRun
from app.models.approval import ApprovalRequest
from app.models.enums import (
    AgentRunStatus,
    ApprovalStatus,
    OrderStatus,
    PaymentStatus,
    SenderType,
    TicketStatus,
)
from app.models.order import Refund
from app.models.ticket import Ticket, TicketMessage
from app.policies.refund_policy import RefundDecisionCode, RefundPolicyService
from app.schemas.tools import SendReplacementInput
from app.tools.action_tools import send_replacement_handler
from app.tools.base import ToolContext
from app.workflows.approval_workflow import ApprovalWorkflow
from tests.conftest import create_customer, create_order


def _mint(client, role: str, customer_id: str | None = None) -> dict[str, str]:
    body = {"role": role}
    if customer_id:
        body["customer_id"] = customer_id
    r = client.post("/api/auth/token", json=body)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_paused_approval(db, email: str, order_number: str, amount: str = "165.00"):
    cust = create_customer(db, email=email)
    order = create_order(db, cust, order_number=order_number, amount=amount)
    t = Ticket(
        ticket_number=f"TKT-{order_number}",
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
            message=f"Please refund ${amount} for {order_number}.",
        )
    )
    db.commit()
    run = AgentRunner(db, FakeLLMProvider()).run_ticket(t.id)
    approval = db.scalar(select(ApprovalRequest).where(ApprovalRequest.ticket_id == t.id))
    assert run.run_status == AgentRunStatus.PAUSED_FOR_APPROVAL
    assert approval is not None and approval.approval_status == ApprovalStatus.PENDING
    return cust, order, t, run, approval


def test_refund_policy_rejects_invalid_amounts_and_replacement_edge_cases(db):
    cust = create_customer(db, email="edge.c3@example.com")
    other = create_customer(db, email="other.c3@example.com")
    order = create_order(db, cust, order_number="ORD-C3-AMT", amount="50.00")
    svc = RefundPolicyService(db)

    for bad in (Decimal("0"), Decimal("-10.00"), Decimal("NaN"), Decimal("Infinity")):
        dec = svc.evaluate(
            order_identifier=order.id,
            authenticated_customer_id=cust.id,
            amount=bad,
            idempotency_key=f"bad-{bad}",
        )
        assert dec.allowed is False
        assert dec.code == RefundDecisionCode.INVALID_AMOUNT

    # Replacement policy checks: unauthorized, fraud, failed payment, cancelled
    fraud_ord = create_order(db, cust, order_number="ORD-C3-RF", amount="40.00", fraud_flag=True)
    unpaid_ord = create_order(
        db, cust, order_number="ORD-C3-UNP", amount="40.00", order_status=OrderStatus.PENDING, payment_status=PaymentStatus.FAILED
    )
    cancel_ord = create_order(
        db, cust, order_number="ORD-C3-CAN", amount="40.00", order_status=OrderStatus.CANCELLED
    )
    t = Ticket(ticket_number="TKT-C3-REP", customer_id=cust.id, subject="Replacement")
    db.add(t)
    db.commit()
    ctx_other = ToolContext(db=db, ticket_id=t.id, agent_run_id="r", authenticated_customer_id=other.id)
    assert send_replacement_handler(SendReplacementInput(order_id=order.id, reason="broken"), ctx_other).reason_code == "UNAUTHORIZED_CUSTOMER"

    ctx_cust = ToolContext(db=db, ticket_id=t.id, agent_run_id="r", authenticated_customer_id=cust.id)
    assert send_replacement_handler(SendReplacementInput(order_id=fraud_ord.id, reason="broken"), ctx_cust).requires_escalation is True
    assert send_replacement_handler(SendReplacementInput(order_id=unpaid_ord.id, reason="broken"), ctx_cust).ok is False
    assert send_replacement_handler(SendReplacementInput(order_id=cancel_ord.id, reason="broken"), ctx_cust).ok is False


def test_approval_api_rbac_draft_edit_then_approve_and_bounds(client, db):
    cust, order, ticket, _, approval = _make_paused_approval(db, "api.c3@example.com", "ORD-C3-API", "165.00")
    other = create_customer(db, email="other.api.c3@example.com")
    db.commit()

    cust_hdrs = _mint(client, "customer", cust.id)
    other_hdrs = _mint(client, "customer", other.id)
    rev_hdrs = _mint(client, "reviewer")

    # Customers strictly blocked from ALL approval & cross-customer endpoints
    assert client.get("/api/approvals", headers=cust_hdrs).status_code == 403
    assert client.get(f"/api/approvals/{approval.id}", headers=cust_hdrs).status_code == 403
    assert client.post(f"/api/approvals/{approval.id}/approve", headers=cust_hdrs, json={}).status_code == 403
    assert client.post(f"/api/approvals/{approval.id}/reject", headers=cust_hdrs, json={}).status_code == 403
    assert client.post(f"/api/approvals/{approval.id}/edit", headers=cust_hdrs, json={"amount": 50}).status_code == 403
    assert client.get(f"/api/customers/{cust.id}", headers=other_hdrs).status_code == 403
    assert client.get(f"/api/orders?customer_id={cust.id}", headers=other_hdrs).status_code == 403

    # Reviewer cannot edit amount above order total
    over = client.post(
        f"/api/approvals/{approval.id}/edit",
        headers=rev_hdrs,
        json={"amount": 250.00, "reviewer_notes": "Invalid edit", "approve": True},
    )
    assert over.status_code == 422

    # Reviewer saves draft edit (approve=false), original_payload preserved
    draft = client.post(
        f"/api/approvals/{approval.id}/edit",
        headers=rev_hdrs,
        json={"amount": 115.00, "reason": "Adjusted partial refund", "reviewer_notes": "Draft edit", "approve": False},
    )
    assert draft.status_code == 200
    assert draft.json()["approval_status"] == "PENDING"
    assert draft.json()["action_payload"]["amount"] == "115.00"
    assert draft.json()["original_payload"]["amount"] == "165.00"

    # Subsequent /approve marks EDITED_APPROVED automatically & executes edited amount once
    approved = client.post(
        f"/api/approvals/{approval.id}/approve",
        headers=rev_hdrs,
        json={"reviewer_notes": "Final approval after draft edit"},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "EDITED_APPROVED"
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 1
    assert db.scalar(select(Refund).where(Refund.order_id == order.id)).amount == Decimal("115.00")

    # Double-approve via HTTP returns 409 Conflict
    dup = client.post(f"/api/approvals/{approval.id}/approve", headers=rev_hdrs, json={})
    assert dup.status_code == 409


def test_concurrent_double_approve_creates_strictly_one_refund(session_factory, reviewer_principal):
    with session_factory() as setup_db:
        _, order, _, _, approval = _make_paused_approval(setup_db, "race.appr@example.com", "ORD-C3-RACE", "150.00")
        approval_id, order_id = approval.id, order.id

    def _try_approve():
        with session_factory() as wdb:
            try:
                ApprovalWorkflow(wdb, FakeLLMProvider()).approve(approval_id, reviewer_principal, reviewer_notes="Concurrent click")
                return "ok"
            except ConflictError:
                return "conflict"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_try_approve)
        f2 = pool.submit(_try_approve)
        outcomes = sorted([f1.result(), f2.result()])

    assert outcomes == ["conflict", "ok"]
    with session_factory() as check_db:
        assert check_db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order_id)) == 1


def test_approval_blocked_if_concurrent_refund_happened_while_waiting(db, reviewer_principal):
    cust, order, _, _, approval = _make_paused_approval(db, "stale.c3@example.com", "ORD-C3-STALE", "155.00")
    # Simulate another refund landing before reviewer approves
    RefundPolicyService(db).create_refund_record(
        order=order, customer_id=cust.id, amount=Decimal("50.00"), reason="Manual partial refund", idempotency_key="manual-prior-1"
    )
    db.commit()

    with pytest.raises(PolicyViolationError) as exc_info:
        ApprovalWorkflow(db, FakeLLMProvider()).approve(approval.id, reviewer_principal, reviewer_notes="Try approve")
    assert exc_info.value.error_code == "ALREADY_REFUNDED"
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 1
    assert db.get(ApprovalRequest, approval.id).approval_status == ApprovalStatus.REJECTED


def test_post_approval_llm_failure_keeps_committed_refund_without_duplication(db_url, db, reviewer_principal):
    _, order, _, run, approval = _make_paused_approval(db, "llmfail.c3@example.com", "ORD-C3-LLMFAIL", "140.00")
    order_id, approval_id, run_id = order.id, approval.id, run.id

    broken_llm = FakeLLMProvider(script=[LLMConfigurationError("Simulated post-approval LLM outage")])
    restarted_engine = build_engine(db_url)
    RestartedSession = sessionmaker(bind=restarted_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        with RestartedSession() as rdb:
            ApprovalWorkflow(rdb, broken_llm).approve(approval_id, reviewer_principal, reviewer_notes="Approved during LLM outage")

        with RestartedSession() as verify_db:
            # Refund was committed exactly once BEFORE resume failed
            assert verify_db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order_id)) == 1
            assert verify_db.get(ApprovalRequest, approval_id).approval_status == ApprovalStatus.APPROVED
            assert verify_db.get(AgentRun, run_id).run_status == AgentRunStatus.FAILED
    finally:
        restarted_engine.dispose()


def test_second_ticket_reuses_existing_pending_approval_without_duplicates(db):
    cust, order, t1, _, approval1 = _make_paused_approval(db, "dupapp.c3@example.com", "ORD-C3-DUPAPP", "190.00")
    t2 = Ticket(
        ticket_number="TKT-C3-DUPAPP2",
        customer_id=cust.id,
        order_id=order.id,
        subject="Second request same order",
        status=TicketStatus.OPEN,
    )
    db.add(t2)
    db.flush()
    db.add(TicketMessage(ticket_id=t2.id, sender_type=SenderType.CUSTOMER, message=f"Please refund $190.00 for {order.order_number}."))
    db.commit()

    AgentRunner(db, FakeLLMProvider()).run_ticket(t2.id)
    approvals = list(db.scalars(select(ApprovalRequest).where(ApprovalRequest.order_id == order.id)).all())
    assert len(approvals) == 1
    assert approvals[0].id == approval1.id
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 0
