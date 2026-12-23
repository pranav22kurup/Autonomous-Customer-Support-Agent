from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import SenderType, TicketPriority, TicketStatus
from app.schemas.common import ORMModel
from app.schemas.customer import CustomerOut
from app.schemas.order import OrderDetailOut


class TicketCreate(BaseModel):
    customer_id: str | None = None
    order_id: str | None = None
    order_number: str | None = None
    subject: str = Field(..., min_length=3, max_length=255)
    message: str = Field(..., min_length=1, max_length=5000)
    priority: TicketPriority = TicketPriority.MEDIUM
    auto_process: bool = False


class TicketMessageCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    sender_type: SenderType | None = None
    is_internal: bool = False


class TicketMessageOut(ORMModel):
    id: str
    ticket_id: str
    sender_type: SenderType
    message: str
    is_internal: bool
    created_at: datetime


class TicketSummaryOut(ORMModel):
    id: str
    ticket_number: str
    customer_id: str
    customer_name: str | None = None
    customer_email: str | None = None
    order_id: str | None = None
    order_number: str | None = None
    subject: str
    status: TicketStatus
    priority: TicketPriority
    escalation_reason: str | None = None
    security_flag: bool
    created_at: datetime
    updated_at: datetime


class TicketDetailOut(TicketSummaryOut):
    customer: CustomerOut | None = None
    order: OrderDetailOut | None = None
    messages: list[TicketMessageOut] = []
