from datetime import datetime
from decimal import Decimal
from typing import Any

from app.models.enums import AgentActionType, AgentRunStatus, ExecutionStatus
from app.schemas.common import ORMModel


class AgentExecutionLogOut(ORMModel):
    id: str
    agent_run_id: str
    step_number: int
    action_type: AgentActionType
    tool_name: str | None = None
    input_data: dict[str, Any] | None = None
    output_data: dict[str, Any] | None = None
    execution_status: ExecutionStatus
    error_message: str | None = None
    tokens_used: int
    execution_time_ms: int
    created_at: datetime


class AgentRunSummaryOut(ORMModel):
    id: str
    ticket_id: str
    run_status: AgentRunStatus
    model_provider: str
    model_name: str
    current_step: int
    max_steps: int
    pending_approval_id: str | None = None
    final_summary: str | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    total_tokens: int
    estimated_cost: Decimal
    execution_time_ms: int


class AgentRunDetailOut(AgentRunSummaryOut):
    logs: list[AgentExecutionLogOut] = []
