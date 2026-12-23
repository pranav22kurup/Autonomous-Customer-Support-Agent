from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import TicketPriority


# --- Tool 1: lookup_customer ---
class LookupCustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str | None = Field(
        default=None,
        description="Optional customer UUID. Defaults to the authenticated ticket customer.",
    )


class LookupCustomerOutput(BaseModel):
    ok: bool
    status: str
    customer: dict[str, Any] | None = None
    recent_orders: list[dict[str, Any]] = []
    error: str | None = None


# --- Tool 2: get_order ---
class GetOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str | None = Field(default=None, description="Order UUID.")
    order_number: str | None = Field(default=None, description="Human-readable order number (e.g. ORD-10001).")


class GetOrderOutput(BaseModel):
    ok: bool
    status: str
    order: dict[str, Any] | None = None
    error: str | None = None


# --- Tool 3: track_shipment ---
class TrackShipmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=1, description="Order UUID or order number (e.g. ORD-10001).")


class TrackShipmentOutput(BaseModel):
    ok: bool
    status: str
    order_id: str | None = None
    order_number: str | None = None
    shipments: list[dict[str, Any]] = []
    error: str | None = None


# --- Tool 4: issue_refund ---
class IssueRefundInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=1, description="Order UUID or order number.")
    amount: Decimal = Field(..., gt=0, description="Refund amount in USD (positive decimal).")
    reason: str = Field(..., min_length=3, max_length=500, description="Clear business reason for the refund.")
    idempotency_key: str = Field(
        ...,
        min_length=4,
        max_length=128,
        description="Unique idempotency key for safe retries (e.g. refund:<ticket_id>:<order_number>).",
    )

    @field_validator("amount")
    @classmethod
    def check_finite_and_precision(cls, v: Decimal) -> Decimal:
        if not v.is_finite():
            raise ValueError("Refund amount must be a finite decimal number")
        return v.quantize(Decimal("0.01"))


class IssueRefundOutput(BaseModel):
    ok: bool
    status: str  # COMPLETED | IDEMPOTENT_REPLAY | REQUIRES_APPROVAL | REJECTED | ESCALATE_FRAUD
    reason_code: str | None = None
    message: str
    refund: dict[str, Any] | None = None
    approval_request_id: str | None = None
    requires_approval: bool = False
    requires_escalation: bool = False
    idempotent_replay: bool = False


# --- Tool 5: send_replacement ---
class ReplacementItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_name: str = Field(..., min_length=1, max_length=200)
    quantity: int = Field(default=1, gt=0, le=100)


class SendReplacementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=1, description="Order UUID or order number.")
    reason: str = Field(..., min_length=3, max_length=500)
    items: list[ReplacementItemInput] = Field(default_factory=list, description="Replacement items; defaults to original order items if omitted.")
    idempotency_key: str | None = Field(default=None, max_length=128)


class SendReplacementOutput(BaseModel):
    ok: bool
    status: str
    reason_code: str | None = None
    message: str
    replacement: dict[str, Any] | None = None
    requires_escalation: bool = False


# --- Tool 6: escalate_to_human ---
class EscalateToHumanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str | None = Field(default=None, description="Ticket UUID; scoped strictly to current ticket.")
    escalation_reason: str = Field(..., min_length=3, max_length=1000)
    priority: TicketPriority = Field(default=TicketPriority.HIGH)


class EscalateToHumanOutput(BaseModel):
    ok: bool
    status: str
    ticket_id: str
    ticket_status: str
    priority: str
    escalation_reason: str
    message: str


# --- Tool 7: reply_to_customer ---
class ReplyToCustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str | None = Field(default=None, description="Ticket UUID; scoped strictly to current ticket.")
    response_message: str = Field(..., min_length=1, max_length=4000)


class ReplyToCustomerOutput(BaseModel):
    ok: bool
    status: str
    ticket_id: str
    message_id: str
    confirmation: str
