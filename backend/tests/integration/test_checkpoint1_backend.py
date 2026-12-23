import os
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.database.session import build_engine
from app.models.customer import Customer
from app.models.enums import OrderStatus, PaymentStatus, RefundStatus, ShipmentStatus, TicketStatus
from app.models.order import Order, OrderItem, Payment, Refund, Shipment
from app.models.ticket import Ticket
from app.services.seed_service import seed_database
from tests.conftest import create_customer, create_order

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _mint_token(client, role: str, customer_id: str | None = None) -> dict[str, str]:
    payload = {"role": role}
    if customer_id:
        payload["customer_id"] = customer_id
    resp = client.post("/api/auth/token", json=payload)
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_alembic_upgrade_downgrade_roundtrip(tmp_path):
    db_file = tmp_path / "alembic_roundtrip.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}
    alembic_bin = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    cmd_base = [str(alembic_bin)] if alembic_bin.exists() else [sys.executable, "-m", "alembic"]

    up1 = subprocess.run([*cmd_base, "upgrade", "head"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert up1.returncode == 0, up1.stderr

    down = subprocess.run([*cmd_base, "downgrade", "base"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert down.returncode == 0, down.stderr

    up2 = subprocess.run([*cmd_base, "upgrade", "head"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert up2.returncode == 0, up2.stderr

    chk = subprocess.run([*cmd_base, "check"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert chk.returncode == 0, chk.stderr + chk.stdout


def test_seed_200_plus_orders_all_scenarios_and_idempotency(db):
    first = seed_database(db, create_demo_tickets=True)
    assert first["skipped"] == 0
    assert first["customers"] >= 50
    assert first["orders"] >= 200
    assert first["tickets"] >= 10

    # Re-running seed must be completely idempotent
    second = seed_database(db, create_demo_tickets=True)
    assert second["skipped"] == 1
    assert second["orders"] == first["orders"]
    assert db.scalar(select(func.count(Order.id))) == first["orders"]

    # Verify all required scenario categories are present
    now = datetime.now(timezone.utc)
    orders = list(db.scalars(select(Order)).all())
    assert len(orders) >= 200

    assert sum(1 for o in orders if o.order_status == OrderStatus.DELIVERED and not o.fraud_flag) >= 50
    assert sum(1 for o in orders if o.order_status == OrderStatus.PARTIALLY_SHIPPED and len(o.shipments) >= 2) >= 10
    assert sum(1 for o in orders if o.order_status == OrderStatus.CANCELLED) >= 10
    assert sum(1 for o in orders if o.fraud_flag) >= 10
    assert sum(1 for o in orders if o.total_amount == Decimal("100.00")) >= 1
    assert sum(
        1
        for o in orders
        if o.delivery_date is not None
        and (now - (o.delivery_date.replace(tzinfo=timezone.utc) if o.delivery_date.tzinfo is None else o.delivery_date)).days > 30
    ) >= 20
    assert db.scalar(select(func.count(Shipment.id)).where(Shipment.shipment_status == ShipmentStatus.DELAYED)) >= 10
    assert db.scalar(select(func.count(Shipment.id)).where(Shipment.shipment_status == ShipmentStatus.IN_TRANSIT)) >= 10
    assert db.scalar(select(func.count(Payment.id)).where(Payment.payment_status == PaymentStatus.FAILED)) >= 10
    assert db.scalar(select(func.count(Refund.id)).where(Refund.refund_status == RefundStatus.COMPLETED)) >= 10

    # Verify referential & monetary consistency on every seeded order
    for o in orders:
        assert len(o.items) >= 1
        assert len(o.payments) >= 1
        items_sum = sum((i.unit_price * i.quantity for i in o.items), Decimal("0.00")).quantize(Decimal("0.01"))
        assert items_sum == o.total_amount.quantize(Decimal("0.01")), f"Mismatch on {o.order_number}"


def test_database_check_constraints(db):
    cust = create_customer(db, email="ck@example.com")
    order = create_order(db, cust, order_number="ORD-CK-1", amount="50.00")

    db.add(OrderItem(order_id=order.id, product_name="Bad Qty", quantity=0, unit_price=Decimal("10.00")))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(
        Refund(
            order_id=order.id,
            customer_id=cust.id,
            amount=Decimal("-5.00"),
            refund_status=RefundStatus.COMPLETED,
            reason="Invalid negative",
            idempotency_key="neg-key-1",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_ticket_api_filters_internal_notes_reopen_401_404_and_409(client, db, monkeypatch):
    # Enforce 401 when no auth header is provided (even with dev headers disabled)
    monkeypatch.setattr(
        "app.api.deps.get_settings",
        lambda: Settings(allow_dev_auth_headers=False, database_url="sqlite:///:memory:"),
    )
    assert client.get("/api/tickets").status_code == 401

    alice = create_customer(db, name="Alice C1", email="alice.c1@example.com")
    bob = create_customer(db, name="Bob C1", email="bob.c1@example.com")
    low_order = create_order(db, alice, order_number="ORD-C1-LOW", amount="45.00")
    high_order = create_order(db, alice, order_number="ORD-C1-HIGH", amount="175.00")
    bob_order = create_order(db, bob, order_number="ORD-C1-BOB", amount="50.00")

    alice_hdrs = _mint_token(client, "customer", alice.id)
    bob_hdrs = _mint_token(client, "customer", bob.id)
    rev_hdrs = _mint_token(client, "reviewer")

    # 404 on unknown IDs
    assert client.get("/api/tickets/nonexistent-id", headers=rev_hdrs).status_code == 404
    assert client.get("/api/agent-runs/nonexistent-id", headers=rev_hdrs).status_code == 404

    # auto_process=True resolves low-value refund ticket immediately
    r_low = client.post(
        "/api/tickets",
        headers=alice_hdrs,
        json={
            "order_number": low_order.order_number,
            "subject": "Low value refund auto",
            "message": f"Please refund $45.00 for {low_order.order_number}.",
            "priority": "LOW",
            "auto_process": True,
        },
    )
    assert r_low.status_code == 201
    low_tid = r_low.json()["id"]
    assert r_low.json()["status"] == "RESOLVED"

    # Reviewer adds internal note -> hidden from customer, visible to reviewer
    note = client.post(
        f"/api/tickets/{low_tid}/messages",
        headers=rev_hdrs,
        json={"message": "INTERNAL: fraud score 0.02", "is_internal": True},
    )
    assert note.status_code == 201
    cust_msgs = client.get(f"/api/tickets/{low_tid}/messages", headers=alice_hdrs).json()
    rev_msgs = client.get(f"/api/tickets/{low_tid}/messages", headers=rev_hdrs).json()
    assert all(not m["is_internal"] for m in cust_msgs)
    assert any(m["is_internal"] for m in rev_msgs)
    cust_detail = client.get(f"/api/tickets/{low_tid}", headers=alice_hdrs).json()
    assert all(not m["is_internal"] for m in cust_detail["messages"])

    # Customer follow-up reopens RESOLVED ticket to OPEN
    follow = client.post(
        f"/api/tickets/{low_tid}/messages",
        headers=alice_hdrs,
        json={"message": "Wait, I also had a follow-up question."},
    )
    assert follow.status_code == 201
    assert client.get(f"/api/tickets/{low_tid}", headers=alice_hdrs).json()["status"] == "OPEN"

    # High-value refund pauses in WAITING_FOR_APPROVAL; re-processing returns 409 Conflict
    r_high = client.post(
        "/api/tickets",
        headers=alice_hdrs,
        json={
            "order_number": high_order.order_number,
            "subject": "High value refund pending",
            "message": f"Please refund $175.00 for {high_order.order_number}.",
            "priority": "URGENT",
            "auto_process": True,
        },
    )
    assert r_high.status_code == 201
    high_tid = r_high.json()["id"]
    assert r_high.json()["status"] == "WAITING_FOR_APPROVAL"
    assert client.post(f"/api/tickets/{high_tid}/process", headers=alice_hdrs).status_code == 409

    # Bob creates his own ticket; filtering & search enforce isolation for customers
    r_bob = client.post(
        "/api/tickets",
        headers=bob_hdrs,
        json={
            "order_number": bob_order.order_number,
            "subject": "Bob private shipping query",
            "message": f"Status for {bob_order.order_number}?",
            "priority": "HIGH",
        },
    )
    assert r_bob.status_code == 201

    assert len(client.get("/api/tickets", headers=alice_hdrs).json()) == 2
    assert len(client.get("/api/tickets", headers=bob_hdrs).json()) == 1
    assert len(client.get("/api/tickets", headers=rev_hdrs).json()) == 3
    assert len(client.get("/api/tickets?status=WAITING_FOR_APPROVAL", headers=rev_hdrs).json()) == 1
    assert len(client.get("/api/tickets?priority=URGENT", headers=rev_hdrs).json()) == 1
    assert len(client.get("/api/tickets?search=private", headers=rev_hdrs).json()) == 1
    assert len(client.get("/api/tickets?search=private", headers=alice_hdrs).json()) == 0
    assert len(client.get("/api/tickets?limit=1&offset=0", headers=rev_hdrs).json()) == 1

    # Verify runs and full trace endpoint
    runs = client.get(f"/api/tickets/{high_tid}/runs", headers=alice_hdrs).json()
    assert len(runs) == 1
    trace = client.get(f"/api/agent-runs/{runs[0]['id']}", headers=alice_hdrs)
    assert trace.status_code == 200
    assert trace.json()["run_status"] == "PAUSED_FOR_APPROVAL"
    assert len(trace.json()["logs"]) > 0
