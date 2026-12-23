from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.approval import ApprovalRequest
from app.models.enums import ApprovalActionType, ApprovalStatus
from app.models.order import Order
from app.models.ticket import Ticket


class ApprovalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, approval_id: str, *, for_update: bool = False) -> ApprovalRequest | None:
        stmt = (
            select(ApprovalRequest)
            .options(
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.customer),
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.messages),
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.order).selectinload(Order.items),
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.order).selectinload(Order.shipments),
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.order).selectinload(Order.payments),
                selectinload(ApprovalRequest.ticket).selectinload(Ticket.order).selectinload(Order.refunds),
            )
            .where(ApprovalRequest.id == approval_id)
        )
        if for_update and self._supports_for_update():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def list_approvals(
        self,
        *,
        status: ApprovalStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ApprovalRequest]:
        stmt = select(ApprovalRequest).options(
            selectinload(ApprovalRequest.ticket).selectinload(Ticket.customer),
            selectinload(ApprovalRequest.ticket).selectinload(Ticket.order),
        )
        if status:
            stmt = stmt.where(ApprovalRequest.approval_status == status)
        stmt = stmt.order_by(ApprovalRequest.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())

    def get_pending_for_order_action(
        self, order_id: str, action_type: ApprovalActionType
    ) -> ApprovalRequest | None:
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.order_id == order_id,
            ApprovalRequest.action_type == action_type,
            ApprovalRequest.approval_status == ApprovalStatus.PENDING,
        )
        return self.db.scalar(stmt)

    def _supports_for_update(self) -> bool:
        bind = self.db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"
