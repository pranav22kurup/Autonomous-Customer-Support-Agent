import concurrent.futures
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.agents.llm.fake import FakeLLMProvider
from app.agents.runner import AgentRunner
from app.models.enums import RefundStatus, SenderType, TicketStatus
from app.models.order import Refund
from app.models.ticket import Ticket, TicketMessage
from app.tools.action_tools import issue_refund_handler
from app.tools.base import ToolContext
from app.schemas.tools import IssueRefundInput
from tests.conftest import create_customer, create_order


def test_sequential_duplicate_and_idempotent_replay(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-IDEM-1", amount="50.00")
    t = Ticket(ticket_number="TKT-IDEM-1", customer_id=cust.id, order_id=order.id, subject="Refund")
    db.add(t)
    db.commit()

    ctx = ToolContext(db=db, ticket_id=t.id, agent_run_id="run-1", authenticated_customer_id=cust.id)
    r1 = issue_refund_handler(
        IssueRefundInput(order_id=order.id, amount=Decimal("50.00"), reason="Defective", idempotency_key="idem-key-1"),
        ctx,
    )
    assert r1.ok is True and r1.status == "COMPLETED"

    # Exact retry -> idempotent replay
    r2 = issue_refund_handler(
        IssueRefundInput(order_id=order.id, amount=Decimal("50.00"), reason="Defective", idempotency_key="idem-key-1"),
        ctx,
    )
    assert r2.ok is True and r2.status == "IDEMPOTENT_REPLAY" and r2.idempotent_replay is True

    # Different key on same order -> strictly rejected
    r3 = issue_refund_handler(
        IssueRefundInput(order_id=order.id, amount=Decimal("50.00"), reason="Again", idempotency_key="idem-key-2"),
        ctx,
    )
    assert r3.ok is False and r3.reason_code == "ALREADY_REFUNDED"
    assert db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order.id)) == 1


def test_database_partial_unique_index_blocks_raw_duplicate(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-UQ-1", amount="40.00")
    db.add(
        Refund(
            order_id=order.id,
            customer_id=cust.id,
            amount=Decimal("40.00"),
            refund_status=RefundStatus.COMPLETED,
            reason="First",
            idempotency_key="uq-key-1",
        )
    )
    db.commit()

    db.add(
        Refund(
            order_id=order.id,
            customer_id=cust.id,
            amount=Decimal("40.00"),
            refund_status=RefundStatus.COMPLETED,
            reason="Second",
            idempotency_key="uq-key-2",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_concurrent_two_tickets_same_order_only_one_refund(session_factory):
    with session_factory() as setup_db:
        cust = create_customer(setup_db, email="race@example.com")
        order = create_order(setup_db, cust, order_number="ORD-RACE-1", amount="75.00")
        t1 = Ticket(ticket_number="TKT-RACE-1", customer_id=cust.id, order_id=order.id, subject="Refund 1", status=TicketStatus.OPEN)
        t2 = Ticket(ticket_number="TKT-RACE-2", customer_id=cust.id, order_id=order.id, subject="Refund 2", status=TicketStatus.OPEN)
        setup_db.add_all([t1, t2])
        setup_db.flush()
        setup_db.add_all([
            TicketMessage(ticket_id=t1.id, sender_type=SenderType.CUSTOMER, message=f"Please refund $75.00 for {order.order_number}."),
            TicketMessage(ticket_id=t2.id, sender_type=SenderType.CUSTOMER, message=f"Please refund $75.00 for {order.order_number}."),
        ])
        setup_db.commit()
        order_id, tid1, tid2 = order.id, t1.id, t2.id

    def _run(tid: str):
        with session_factory() as wdb:
            return AgentRunner(wdb, FakeLLMProvider()).run_ticket(tid).id

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run, tid1)
        f2 = pool.submit(_run, tid2)
        f1.result()
        f2.result()

    with session_factory() as check_db:
        count = check_db.scalar(select(func.count(Refund.id)).where(Refund.order_id == order_id))
        assert count == 1
