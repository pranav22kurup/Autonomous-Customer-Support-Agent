from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ApprovalActionType, ApprovalStatus
from app.schemas.common import ORMModel
from app.schemas.customer import CustomerOut
from app.schemas.order import OrderDetailOut
from app.schemas.ticket import TicketMessageOut, TicketSummaryOut


class ApprovalDecisionRequest(BaseModel):
    reviewer_notes: str = Field(default="", max_length=2000)


class ApprovalEditRequest(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, min_length=3, max_length=1000)
    reviewer_notes: str = Field(default="", max_length=2000)
    approve: bool = True


class ApprovalRequestOut(ORMModel):
    id: str
    ticket_id: str
    ticket_number: str | None = None
    agent_run_id: str
    order_id: str | None = None
    order_number: str | None = None
    customer_name: str | None = None
    customer_email: str | None = None
    action_type: ApprovalActionType
    action_payload: dict[str, Any]
    original_payload: dict[str, Any]
    approval_status: ApprovalStatus
    reviewer_id: str | None = None
    reviewer_notes: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None


class ApprovalDetailOut(ApprovalRequestOut):
    ticket: TicketSummaryOut | None = None
    customer: CustomerOut | None = None
    order: OrderDetailOut | None = None
    messages: list[TicketMessageOut] = []
