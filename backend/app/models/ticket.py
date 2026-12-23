from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import SenderType, TicketPriority, TicketStatus

if TYPE_CHECKING:
    from app.models.agent import AgentRun
    from app.models.approval import ApprovalRequest
    from app.models.customer import Customer
    from app.models.order import Order


class Ticket(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "tickets"

    ticket_number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    order_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[TicketStatus] = mapped_column(
        SAEnum(TicketStatus, native_enum=False, length=32),
        default=TicketStatus.OPEN,
        index=True,
        nullable=False,
    )
    priority: Mapped[TicketPriority] = mapped_column(
        SAEnum(TicketPriority, native_enum=False, length=16),
        default=TicketPriority.MEDIUM,
        index=True,
        nullable=False,
    )
    escalation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    security_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    customer: Mapped["Customer"] = relationship(back_populates="tickets")
    order: Mapped["Order | None"] = relationship()
    messages: Mapped[list["TicketMessage"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="TicketMessage.created_at",
    )
    agent_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="AgentRun.started_at.desc()",
    )
    approval_requests: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="ApprovalRequest.created_at.desc()",
    )


class TicketMessage(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "ticket_messages"

    ticket_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sender_type: Mapped[SenderType] = mapped_column(
        SAEnum(SenderType, native_enum=False, length=24),
        nullable=False,
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    ticket: Mapped["Ticket"] = relationship(back_populates="messages")
