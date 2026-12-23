from datetime import datetime
from decimal import Decimal
from typing import Any

from app.models.enums import OrderStatus, PaymentStatus, RefundStatus, ReplacementStatus, ShipmentStatus
from app.schemas.common import ORMModel


class OrderItemOut(ORMModel):
    id: str
    product_name: str
    quantity: int
    unit_price: Decimal


class ShipmentOut(ORMModel):
    id: str
    tracking_number: str
    carrier: str
    shipment_status: ShipmentStatus
    shipped_items_summary: str | None = None
    estimated_delivery: datetime | None = None
    actual_delivery: datetime | None = None


class PaymentOut(ORMModel):
    id: str
    payment_method: str
    payment_status: PaymentStatus
    amount: Decimal
    transaction_reference: str


class RefundOut(ORMModel):
    id: str
    order_id: str
    customer_id: str
    amount: Decimal
    refund_status: RefundStatus
    reason: str
    idempotency_key: str
    created_at: datetime


class ReplacementOut(ORMModel):
    id: str
    order_id: str
    customer_id: str
    ticket_id: str | None = None
    replacement_status: ReplacementStatus
    reason: str
    items: list[dict[str, Any]]
    idempotency_key: str
    created_at: datetime


class OrderSummaryOut(ORMModel):
    id: str
    customer_id: str
    order_number: str
    order_status: OrderStatus
    total_amount: Decimal
    order_date: datetime
    delivery_date: datetime | None = None
    fraud_flag: bool
    fraud_reason: str | None = None
    created_at: datetime


class OrderDetailOut(OrderSummaryOut):
    items: list[OrderItemOut] = []
    shipments: list[ShipmentOut] = []
    payments: list[PaymentOut] = []
    refunds: list[RefundOut] = []
    replacements: list[ReplacementOut] = []
