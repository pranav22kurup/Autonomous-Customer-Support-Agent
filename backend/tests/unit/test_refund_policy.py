from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.enums import OrderStatus, PaymentStatus
from app.policies.refund_policy import RefundDecisionCode, RefundPolicyService
from tests.conftest import create_customer, create_order


def test_auto_refund_under_100_allowed(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P1", amount="65.00", delivery_days_ago=5)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("65.00"),
        idempotency_key="key-p1",
    )
    assert decision.allowed is True
    assert decision.code == RefundDecisionCode.ALLOWED_AUTO


def test_refund_exactly_100_allowed_auto(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P2", amount="100.00", delivery_days_ago=10)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.order_number,
        authenticated_customer_id=cust.id,
        amount=Decimal("100.00"),
        idempotency_key="key-p2",
    )
    assert decision.allowed is True
    assert decision.code == RefundDecisionCode.ALLOWED_AUTO


def test_refund_over_100_requires_human_approval(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P3", amount="100.01", delivery_days_ago=2)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("100.01"),
        idempotency_key="key-p3",
    )
    assert decision.allowed is False
    assert decision.requires_approval is True
    assert decision.code == RefundDecisionCode.REQUIRES_APPROVAL


def test_refund_over_100_allowed_when_approval_verified(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P3B", amount="150.00", delivery_days_ago=2)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("150.00"),
        idempotency_key="key-p3b",
        approval_verified=True,
    )
    assert decision.allowed is True
    assert decision.code == RefundDecisionCode.ALLOWED_WITH_APPROVAL


def test_delivery_date_uses_actual_delivery_not_order_date(db):
    cust = create_customer(db)
    # Ordered 50 days ago, but DELIVERED only 10 days ago -> MUST BE ELIGIBLE!
    order = create_order(
        db, cust, order_number="ORD-P4A", amount="50.00", order_days_ago=50, delivery_days_ago=10
    )
    ok_dec = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("50.00"),
        idempotency_key="key-p4a",
    )
    assert ok_dec.allowed is True

    # Delivered 31 days ago -> MUST BE REJECTED!
    old_order = create_order(
        db, cust, order_number="ORD-P4B", amount="50.00", order_days_ago=35, delivery_days_ago=31
    )
    rej_dec = RefundPolicyService(db).evaluate(
        order_identifier=old_order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("50.00"),
        idempotency_key="key-p4b",
    )
    assert rej_dec.allowed is False
    assert rej_dec.code == RefundDecisionCode.DELIVERY_WINDOW_EXPIRED


def test_delivered_without_actual_delivery_date_fails_closed(db):
    cust = create_customer(db)
    order = create_order(
        db, cust, order_number="ORD-P4C", amount="40.00", order_status=OrderStatus.DELIVERED, delivery_days_ago=None
    )
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("40.00"),
        idempotency_key="key-p4c",
    )
    assert decision.allowed is False
    assert decision.code == RefundDecisionCode.DELIVERY_DATE_UNVERIFIABLE
    assert decision.requires_escalation is True


def test_one_refund_per_order_enforced(db):
    cust = create_customer(db)
    order = create_order(
        db, cust, order_number="ORD-P5", amount="60.00", with_prior_refund=True
    )
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("60.00"),
        idempotency_key="new-key-p5",
    )
    assert decision.allowed is False
    assert decision.code == RefundDecisionCode.ALREADY_REFUNDED


def test_fraud_flagged_order_blocked_even_with_approval_flag(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P6", amount="40.00", fraud_flag=True)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("40.00"),
        idempotency_key="key-p6",
        approval_verified=True,
    )
    assert decision.allowed is False
    assert decision.code == RefundDecisionCode.FRAUD_FLAGGED
    assert decision.requires_escalation is True


def test_unauthorized_customer_checked_before_other_order_details(db):
    alice = create_customer(db, name="Alice", email="alice2@example.com")
    bob = create_customer(db, name="Bob", email="bob2@example.com")
    bob_order = create_order(db, bob, order_number="ORD-P7", amount="40.00", fraud_flag=True)
    decision = RefundPolicyService(db).evaluate(
        order_identifier=bob_order.id,
        authenticated_customer_id=alice.id,
        amount=Decimal("40.00"),
        idempotency_key="key-p7",
    )
    # Must reveal UNAUTHORIZED_CUSTOMER, NOT FRAUD_FLAGGED!
    assert decision.allowed is False
    assert decision.code == RefundDecisionCode.UNAUTHORIZED_CUSTOMER
    assert decision.requires_escalation is True
    assert decision.order is None


def test_failed_payment_and_amount_exceeding_total_rejected(db):
    cust = create_customer(db)
    failed = create_order(
        db, cust, order_number="ORD-P8", amount="50.00", order_status=OrderStatus.PENDING, payment_status=PaymentStatus.FAILED
    )
    d1 = RefundPolicyService(db).evaluate(
        order_identifier=failed.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("50.00"),
        idempotency_key="key-p8",
    )
    assert d1.allowed is False
    assert d1.code == RefundDecisionCode.PAYMENT_NOT_CAPTURED

    paid = create_order(db, cust, order_number="ORD-P9", amount="30.00")
    d2 = RefundPolicyService(db).evaluate(
        order_identifier=paid.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("50.00"),
        idempotency_key="key-p9",
    )
    assert d2.allowed is False
    assert d2.code == RefundDecisionCode.AMOUNT_EXCEEDS_ORDER_TOTAL


def test_idempotency_replay_and_conflict(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P10", amount="45.00")
    svc = RefundPolicyService(db)
    svc.create_refund_record(
        order=order, customer_id=cust.id, amount=Decimal("45.00"), reason="ok", idempotency_key="idem-same"
    )
    db.commit()

    replay = svc.evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("45.00"),
        idempotency_key="idem-same",
    )
    assert replay.allowed is True
    assert replay.idempotent_replay is True
    assert replay.code == RefundDecisionCode.IDEMPOTENT_REPLAY

    conflict = svc.evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("20.00"),
        idempotency_key="idem-same",
    )
    assert conflict.allowed is False
    assert conflict.code == RefundDecisionCode.IDEMPOTENCY_KEY_CONFLICT


def test_exact_30_day_boundary_allowed(db):
    cust = create_customer(db)
    order = create_order(db, cust, order_number="ORD-P11", amount="25.00", delivery_days_ago=30)
    exact_now = order.delivery_date.replace(tzinfo=timezone.utc) + timedelta(days=30)
    d_ok = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("25.00"),
        idempotency_key="key-p11",
        now=exact_now,
    )
    assert d_ok.allowed is True

    d_exp = RefundPolicyService(db).evaluate(
        order_identifier=order.id,
        authenticated_customer_id=cust.id,
        amount=Decimal("25.00"),
        idempotency_key="key-p11-b",
        now=exact_now + timedelta(seconds=1),
    )
    assert d_exp.allowed is False
    assert d_exp.code == RefundDecisionCode.DELIVERY_WINDOW_EXPIRED
