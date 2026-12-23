from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    OrderStatus,
    PaymentStatus,
    RefundStatus,
    ReplacementStatus,
    ShipmentStatus,
)

if TYPE_CHECKING:
    from app.models.customer import Customer


class Order(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_orders_total_non_negative"),
    )

    customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    order_number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    order_status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus, native_enum=False, length=32),
        default=OrderStatus.PROCESSING,
        index=True,
        nullable=False,
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    order_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivery_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fraud_flag: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    fraud_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    customer: Mapped["Customer"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.id"
    )
    shipments: Mapped[list["Shipment"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="Shipment.id"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="Payment.id"
    )
    refunds: Mapped[list["Refund"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="Refund.created_at"
    )
    replacements: Mapped[list["ReplacementRequest"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="ReplacementRequest.created_at"
    )


class OrderItem(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_qty_positive"),
        CheckConstraint("unit_price >= 0", name="ck_order_items_price_non_negative"),
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")


class Shipment(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "shipments"

    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    tracking_number: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    carrier: Mapped[str] = mapped_column(String(64), nullable=False)
    shipment_status: Mapped[ShipmentStatus] = mapped_column(
        SAEnum(ShipmentStatus, native_enum=False, length=32),
        default=ShipmentStatus.PENDING,
        index=True,
        nullable=False,
    )
    shipped_items_summary: Mapped[str | None] = mapped_column(String(255), nullable=True)
    estimated_delivery: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_delivery: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    order: Mapped["Order"] = relationship(back_populates="shipments")


class Payment(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_payments_amount_non_negative"),
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    payment_method: Mapped[str] = mapped_column(String(64), nullable=False)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        SAEnum(PaymentStatus, native_enum=False, length=32),
        default=PaymentStatus.PAID,
        index=True,
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    transaction_reference: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="payments")


class Refund(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """
    Financial refund ledger with strict database-level constraints:
    - Unique `idempotency_key` prevents duplicate retries.
    - Partial unique index on `order_id` WHERE refund_status IN ('PENDING', 'COMPLETED')
      guarantees at most ONE active/completed refund per order under concurrency.
    """

    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refunds_amount_positive"),
        Index(
            "uq_refunds_active_order_id",
            "order_id",
            unique=True,
            sqlite_where=text("refund_status IN ('PENDING', 'COMPLETED')"),
            postgresql_where=text("refund_status IN ('PENDING', 'COMPLETED')"),
        ),
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    refund_status: Mapped[RefundStatus] = mapped_column(
        SAEnum(RefundStatus, native_enum=False, length=32),
        default=RefundStatus.COMPLETED,
        index=True,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="refunds")
    customer: Mapped["Customer"] = relationship(back_populates="refunds")


class ReplacementRequest(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Persistent replacement shipment requests created by `send_replacement`."""

    __tablename__ = "replacement_requests"

    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    ticket_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("tickets.id", ondelete="SET NULL"),
        nullable=True,
    )
    replacement_status: Mapped[ReplacementStatus] = mapped_column(
        SAEnum(ReplacementStatus, native_enum=False, length=32),
        default=ReplacementStatus.REQUESTED,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="replacements")
