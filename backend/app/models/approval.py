from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from app.models.enums import ApprovalActionType, ApprovalStatus

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class ApprovalRequest(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "approval_requests"
    __table_args__ = (
        Index(
            "uq_approvals_pending_order_action",
            "order_id",
            "action_type",
            unique=True,
            sqlite_where=text("approval_status = 'PENDING' AND order_id IS NOT NULL"),
            postgresql_where=text("approval_status = 'PENDING' AND order_id IS NOT NULL"),
        ),
    )

    ticket_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    order_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action_type: Mapped[ApprovalActionType] = mapped_column(
        SAEnum(ApprovalActionType, native_enum=False, length=32),
        nullable=False,
    )
    action_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    original_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    approval_status: Mapped[ApprovalStatus] = mapped_column(
        SAEnum(ApprovalStatus, native_enum=False, length=32),
        default=ApprovalStatus.PENDING,
        index=True,
        nullable=False,
    )
    reviewer_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ticket: Mapped["Ticket"] = relationship(back_populates="approval_requests")
