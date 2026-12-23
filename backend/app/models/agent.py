from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import AgentActionType, AgentRunStatus, ExecutionStatus

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class AgentRun(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "agent_runs"

    ticket_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    run_status: Mapped[AgentRunStatus] = mapped_column(
        SAEnum(AgentRunStatus, native_enum=False, length=32),
        default=AgentRunStatus.RUNNING,
        index=True,
        nullable=False,
    )
    model_provider: Mapped[str] = mapped_column(String(32), default="fake", nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    current_step: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_steps: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    # Persistent serialized conversation history & pending tool state for crash/restart recovery
    conversation_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    pending_approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    final_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0.000000"), nullable=False)
    execution_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    ticket: Mapped["Ticket"] = relationship(back_populates="agent_runs")
    logs: Mapped[list["AgentExecutionLog"]] = relationship(
        back_populates="agent_run",
        cascade="all, delete-orphan",
        order_by="AgentExecutionLog.step_number, AgentExecutionLog.created_at",
    )


class AgentExecutionLog(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "agent_execution_logs"

    agent_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    action_type: Mapped[AgentActionType] = mapped_column(
        SAEnum(AgentActionType, native_enum=False, length=32),
        nullable=False,
    )
    tool_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    output_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    execution_status: Mapped[ExecutionStatus] = mapped_column(
        SAEnum(ExecutionStatus, native_enum=False, length=24),
        nullable=False,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    execution_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    agent_run: Mapped["AgentRun"] = relationship(back_populates="logs")
