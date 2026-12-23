from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.base import ensure_utc, utc_now
from app.models.enums import OrderStatus, PaymentStatus, RefundStatus
from app.models.order import Order, Refund
from app.repositories.order_repo import OrderRepository


class RefundDecisionCode(str, Enum):
    ALLOWED_AUTO = "ALLOWED_AUTO"
    ALLOWED_WITH_APPROVAL = "ALLOWED_WITH_APPROVAL"
    REQUIRES_APPROVAL = "REQUIRES_APPROVAL"
    IDEMPOTENT_REPLAY = "IDEMPOTENT_REPLAY"
    IDEMPOTENCY_KEY_CONFLICT = "IDEMPOTENCY_KEY_CONFLICT"
    INVALID_AMOUNT = "INVALID_AMOUNT"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    UNAUTHORIZED_CUSTOMER = "UNAUTHORIZED_CUSTOMER"
    FRAUD_FLAGGED = "FRAUD_FLAGGED"
    PAYMENT_NOT_CAPTURED = "PAYMENT_NOT_CAPTURED"
    ALREADY_REFUNDED = "ALREADY_REFUNDED"
    AMOUNT_EXCEEDS_ORDER_TOTAL = "AMOUNT_EXCEEDS_ORDER_TOTAL"
    DELIVERY_WINDOW_EXPIRED = "DELIVERY_WINDOW_EXPIRED"
    DELIVERY_DATE_UNVERIFIABLE = "DELIVERY_DATE_UNVERIFIABLE"


@dataclass(frozen=True)
class RefundPolicyDecision:
    allowed: bool
    code: RefundDecisionCode
    message: str
    requires_approval: bool = False
    requires_escalation: bool = False
    idempotent_replay: bool = False
    order: Order | None = None
    existing_refund: Refund | None = None
    normalized_amount: Decimal | None = None
    days_since_delivery: int | None = None


class RefundPolicyService:
    """
    Centralized, deterministic refund policy enforcement service.

    Every refund request (automatic tool call, human approval verification,
    or edited approval execution) MUST pass through this single service.
    The LLM is never allowed to bypass or override these rules.
    """

    def __init__(
        self,
        db: Session,
        *,
        auto_refund_max_amount: Decimal | None = None,
        refund_window_days: int | None = None,
    ):
        settings = get_settings()
        self.db = db
        self.order_repo = OrderRepository(db)
        self.auto_refund_max_amount = (
            auto_refund_max_amount
            if auto_refund_max_amount is not None
            else settings.auto_refund_max_amount
        )
        self.refund_window_days = (
            refund_window_days
            if refund_window_days is not None
            else settings.refund_window_days
        )

    def evaluate(
        self,
        *,
        order_identifier: str,
        authenticated_customer_id: str,
        amount: Decimal,
        idempotency_key: str,
        approval_verified: bool = False,
        ignore_existing_refund_id: str | None = None,
        for_update: bool = False,
        now: datetime | None = None,
    ) -> RefundPolicyDecision:
        """
        Deterministically validate a refund request against all business policies.

        Order of checks is deliberate so unauthorized callers never learn order
        details (fraud flag, refund history, totals, or delivery dates).
        """
        eval_now = ensure_utc(now) or utc_now()

        # 1. Validate numeric amount strictly as Decimal
        try:
            normalized_amount = Decimal(str(amount))
            if not normalized_amount.is_finite():
                raise InvalidOperation("Non-finite decimal")
            normalized_amount = normalized_amount.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError, TypeError):
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.INVALID_AMOUNT,
                message="Refund amount must be a valid finite decimal number.",
            )

        if normalized_amount <= Decimal("0.00"):
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.INVALID_AMOUNT,
                message="Refund amount must be strictly greater than $0.00.",
            )

        # 2. Order existence (optionally row-locked on PostgreSQL)
        order = self.order_repo.get_by_id_or_number(order_identifier, for_update=for_update)
        if order is None:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.ORDER_NOT_FOUND,
                message=f"Order '{order_identifier}' was not found.",
            )

        # 3. Policy 6: Customer authorization (MUST run before disclosing any order state)
        if order.customer_id != authenticated_customer_id:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.UNAUTHORIZED_CUSTOMER,
                message="Access denied: you are not authorized to request a refund for this order.",
                requires_escalation=True,
            )

        # 4. Idempotency key replay check (for safe retries)
        existing_by_key = self.order_repo.get_refund_by_idempotency_key(idempotency_key)
        if existing_by_key is not None:
            if (
                existing_by_key.order_id == order.id
                and existing_by_key.customer_id == authenticated_customer_id
                and existing_by_key.amount.quantize(Decimal("0.01")) == normalized_amount
            ):
                return RefundPolicyDecision(
                    allowed=True,
                    code=RefundDecisionCode.IDEMPOTENT_REPLAY,
                    message="Refund was already processed for this idempotency key.",
                    idempotent_replay=True,
                    order=order,
                    existing_refund=existing_by_key,
                    normalized_amount=normalized_amount,
                )
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.IDEMPOTENCY_KEY_CONFLICT,
                message="Idempotency key has already been used for a different refund request.",
                order=order,
            )

        # 5. Policy 5: Fraud protection (always escalate, never refund even if approved accidentally)
        if order.fraud_flag:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.FRAUD_FLAGGED,
                message="Order is flagged for potential fraud. Refund cannot be issued automatically and must be escalated.",
                requires_escalation=True,
                order=order,
                normalized_amount=normalized_amount,
            )

        # 6. Policy 4: Maximum one refund per order (check active/completed refunds)
        active_refund = self.order_repo.get_active_refund_for_order(order.id)
        if active_refund is not None and active_refund.id != ignore_existing_refund_id:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.ALREADY_REFUNDED,
                message=(
                    f"Order {order.order_number} already has a {active_refund.refund_status.value.lower()} "
                    f"refund of ${active_refund.amount:.2f}. Only one refund per order is permitted."
                ),
                order=order,
                existing_refund=active_refund,
                normalized_amount=normalized_amount,
            )

        # 7. Payment capture check (cannot refund failed/unpaid orders)
        paid_total = sum(
            (p.amount for p in order.payments if p.payment_status == PaymentStatus.PAID),
            Decimal("0.00"),
        )
        has_refunded_payment = any(p.payment_status == PaymentStatus.REFUNDED for p in order.payments)
        if has_refunded_payment:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.ALREADY_REFUNDED,
                message=f"Payment for order {order.order_number} has already been refunded.",
                order=order,
                normalized_amount=normalized_amount,
            )
        if paid_total <= Decimal("0.00"):
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.PAYMENT_NOT_CAPTURED,
                message=(
                    f"Order {order.order_number} has no captured payment eligible for refund "
                    "(payment may have failed, been voided, or is still pending)."
                ),
                order=order,
                normalized_amount=normalized_amount,
            )

        # 8. Amount upper bound check against paid amount & order total
        max_refundable = min(order.total_amount, paid_total).quantize(Decimal("0.01"))
        if normalized_amount > max_refundable:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.AMOUNT_EXCEEDS_ORDER_TOTAL,
                message=(
                    f"Requested refund amount ${normalized_amount:.2f} exceeds the refundable "
                    f"order payment amount of ${max_refundable:.2f}."
                ),
                order=order,
                normalized_amount=normalized_amount,
            )

        # 9. Policy 3: 30-day delivery date restriction (strictly uses actual delivery date)
        actual_delivery = ensure_utc(order.delivery_date)
        if actual_delivery is None and order.shipments:
            delivered_dates = [
                ensure_utc(s.actual_delivery)
                for s in order.shipments
                if s.actual_delivery is not None
            ]
            if delivered_dates and order.order_status == OrderStatus.DELIVERED:
                actual_delivery = max(delivered_dates)

        days_since_delivery: int | None = None
        if actual_delivery is not None:
            elapsed = eval_now - actual_delivery
            days_since_delivery = elapsed.days
            if elapsed > timedelta(days=self.refund_window_days):
                return RefundPolicyDecision(
                    allowed=False,
                    code=RefundDecisionCode.DELIVERY_WINDOW_EXPIRED,
                    message=(
                        f"Refund window expired: order {order.order_number} was delivered "
                        f"{days_since_delivery} days ago (policy limit is {self.refund_window_days} days "
                        "after actual delivery date)."
                    ),
                    order=order,
                    normalized_amount=normalized_amount,
                    days_since_delivery=days_since_delivery,
                )
        elif order.order_status == OrderStatus.DELIVERED:
            # Fail closed if order claims DELIVERED without an actual delivery timestamp
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.DELIVERY_DATE_UNVERIFIABLE,
                message=(
                    f"Order {order.order_number} is marked delivered but lacks a verified "
                    "actual delivery date; escalating for manual review."
                ),
                requires_escalation=True,
                order=order,
                normalized_amount=normalized_amount,
            )

        # 10. Policies 1 & 2: Threshold check ($100.00 auto vs > $100.00 human approval)
        if normalized_amount > self.auto_refund_max_amount and not approval_verified:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.REQUIRES_APPROVAL,
                message=(
                    f"Refund of ${normalized_amount:.2f} exceeds the automatic approval limit "
                    f"of ${self.auto_refund_max_amount:.2f}. Human reviewer approval is required."
                ),
                requires_approval=True,
                order=order,
                normalized_amount=normalized_amount,
                days_since_delivery=days_since_delivery,
            )

        return RefundPolicyDecision(
            allowed=True,
            code=(
                RefundDecisionCode.ALLOWED_WITH_APPROVAL
                if approval_verified and normalized_amount > self.auto_refund_max_amount
                else RefundDecisionCode.ALLOWED_AUTO
            ),
            message="Refund request satisfies all policy requirements.",
            order=order,
            normalized_amount=normalized_amount,
            days_since_delivery=days_since_delivery,
        )

    def check_replacement_eligibility(
        self,
        *,
        order_identifier: str,
        authenticated_customer_id: str,
        for_update: bool = False,
    ) -> RefundPolicyDecision:
        """Validate ownership, fraud flag, and payment before issuing a replacement."""
        order = self.order_repo.get_by_id_or_number(order_identifier, for_update=for_update)
        if order is None:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.ORDER_NOT_FOUND,
                message=f"Order '{order_identifier}' was not found.",
            )
        if order.customer_id != authenticated_customer_id:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.UNAUTHORIZED_CUSTOMER,
                message="Access denied: you are not authorized to request a replacement for this order.",
                requires_escalation=True,
            )
        if order.fraud_flag:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.FRAUD_FLAGGED,
                message="Order is flagged for potential fraud. Replacement cannot be issued automatically and must be escalated.",
                requires_escalation=True,
                order=order,
            )
        paid_total = sum(
            (p.amount for p in order.payments if p.payment_status == PaymentStatus.PAID),
            Decimal("0.00"),
        )
        if paid_total <= Decimal("0.00"):
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.PAYMENT_NOT_CAPTURED,
                message=f"Order {order.order_number} does not have a paid/captured payment for replacement.",
                order=order,
            )
        if order.order_status == OrderStatus.CANCELLED:
            return RefundPolicyDecision(
                allowed=False,
                code=RefundDecisionCode.INVALID_AMOUNT,
                message=f"Order {order.order_number} is cancelled and not eligible for replacement.",
                order=order,
            )
        return RefundPolicyDecision(
            allowed=True,
            code=RefundDecisionCode.ALLOWED_AUTO,
            message="Replacement request satisfies policy requirements.",
            order=order,
        )

    def create_refund_record(
        self,
        *,
        order: Order,
        customer_id: str,
        amount: Decimal,
        reason: str,
        idempotency_key: str,
    ) -> Refund:
        refund = Refund(
            order_id=order.id,
            customer_id=customer_id,
            amount=amount.quantize(Decimal("0.01")),
            refund_status=RefundStatus.COMPLETED,
            reason=reason.strip(),
            idempotency_key=idempotency_key,
        )
        self.db.add(refund)
        # Update payment status to REFUNDED if refund equals full paid amount
        paid_total = sum(
            (p.amount for p in order.payments if p.payment_status == PaymentStatus.PAID),
            Decimal("0.00"),
        )
        if paid_total > Decimal("0.00") and amount >= paid_total:
            for payment in order.payments:
                if payment.payment_status == PaymentStatus.PAID:
                    payment.payment_status = PaymentStatus.REFUNDED
        self.db.flush()
        return refund
