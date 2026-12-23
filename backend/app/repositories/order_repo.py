from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import RefundStatus
from app.models.order import Order, Refund, ReplacementRequest


class OrderRepository:
    def __init__(self, db: Session):
        self.db = db

    def _base_options(self):
        return (
            selectinload(Order.items),
            selectinload(Order.shipments),
            selectinload(Order.payments),
            selectinload(Order.refunds),
            selectinload(Order.replacements),
        )

    def get_by_id(self, order_id: str, *, for_update: bool = False) -> Order | None:
        stmt = select(Order).options(*self._base_options()).where(Order.id == order_id)
        if for_update and self._supports_for_update():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_number(self, order_number: str, *, for_update: bool = False) -> Order | None:
        stmt = (
            select(Order)
            .options(*self._base_options())
            .where(Order.order_number == order_number.strip().upper())
        )
        if for_update and self._supports_for_update():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_id_or_number(self, identifier: str, *, for_update: bool = False) -> Order | None:
        cleaned = identifier.strip()
        stmt = (
            select(Order)
            .options(*self._base_options())
            .where(or_(Order.id == cleaned, Order.order_number == cleaned.upper()))
        )
        if for_update and self._supports_for_update():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def list_by_customer(self, customer_id: str, limit: int = 50) -> list[Order]:
        stmt = (
            select(Order)
            .options(*self._base_options())
            .where(Order.customer_id == customer_id)
            .order_by(Order.order_date.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def list_all(
        self,
        *,
        customer_id: str | None = None,
        status: str | None = None,
        fraud_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Order]:
        stmt = select(Order).options(*self._base_options())
        if customer_id:
            stmt = stmt.where(Order.customer_id == customer_id)
        if status:
            stmt = stmt.where(Order.order_status == status)
        if fraud_only:
            stmt = stmt.where(Order.fraud_flag.is_(True))
        stmt = stmt.order_by(Order.order_date.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())

    def get_active_refund_for_order(self, order_id: str) -> Refund | None:
        stmt = select(Refund).where(
            Refund.order_id == order_id,
            Refund.refund_status.in_([RefundStatus.PENDING, RefundStatus.COMPLETED]),
        )
        return self.db.scalar(stmt)

    def get_refund_by_idempotency_key(self, idempotency_key: str) -> Refund | None:
        stmt = select(Refund).where(Refund.idempotency_key == idempotency_key)
        return self.db.scalar(stmt)

    def get_replacement_by_idempotency_key(self, idempotency_key: str) -> ReplacementRequest | None:
        stmt = select(ReplacementRequest).where(
            ReplacementRequest.idempotency_key == idempotency_key
        )
        return self.db.scalar(stmt)

    def _supports_for_update(self) -> bool:
        bind = self.db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"
