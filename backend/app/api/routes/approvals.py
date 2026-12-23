from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_reviewer
from app.core.exceptions import NotFoundError
from app.core.security import Principal
from app.database.session import get_db
from app.models.approval import ApprovalRequest
from app.models.enums import ApprovalStatus
from app.repositories.approval_repo import ApprovalRepository
from app.schemas.approval import (
    ApprovalDecisionRequest,
    ApprovalDetailOut,
    ApprovalEditRequest,
    ApprovalRequestOut,
)
from app.schemas.customer import CustomerOut
from app.schemas.order import OrderDetailOut
from app.schemas.ticket import TicketMessageOut, TicketSummaryOut
from app.workflows.approval_workflow import ApprovalWorkflow

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _to_out(a: ApprovalRequest) -> ApprovalRequestOut:
    ticket = a.ticket
    return ApprovalRequestOut(
        id=a.id,
        ticket_id=a.ticket_id,
        ticket_number=ticket.ticket_number if ticket else None,
        agent_run_id=a.agent_run_id,
        order_id=a.order_id,
        order_number=(
            (a.action_payload or {}).get("order_number")
            or (ticket.order.order_number if ticket and ticket.order else None)
        ),
        customer_name=ticket.customer.name if ticket and ticket.customer else None,
        customer_email=ticket.customer.email if ticket and ticket.customer else None,
        action_type=a.action_type,
        action_payload=a.action_payload,
        original_payload=a.original_payload,
        approval_status=a.approval_status,
        reviewer_id=a.reviewer_id,
        reviewer_notes=a.reviewer_notes,
        created_at=a.created_at,
        reviewed_at=a.reviewed_at,
    )


def _to_detail(a: ApprovalRequest) -> ApprovalDetailOut:
    ticket = a.ticket
    ticket_summary = None
    if ticket:
        ticket_summary = TicketSummaryOut(
            id=ticket.id,
            ticket_number=ticket.ticket_number,
            customer_id=ticket.customer_id,
            customer_name=ticket.customer.name if ticket.customer else None,
            customer_email=ticket.customer.email if ticket.customer else None,
            order_id=ticket.order_id,
            order_number=ticket.order.order_number if ticket.order else None,
            subject=ticket.subject,
            status=ticket.status,
            priority=ticket.priority,
            escalation_reason=ticket.escalation_reason,
            security_flag=ticket.security_flag,
            created_at=ticket.created_at,
            updated_at=ticket.updated_at,
        )
    return ApprovalDetailOut(
        **_to_out(a).model_dump(),
        ticket=ticket_summary,
        customer=CustomerOut.model_validate(ticket.customer) if ticket and ticket.customer else None,
        order=OrderDetailOut.model_validate(ticket.order) if ticket and ticket.order else None,
        messages=[TicketMessageOut.model_validate(m) for m in ticket.messages] if ticket else [],
    )


@router.get("", response_model=list[ApprovalRequestOut])
def list_approvals(
    approval_status: ApprovalStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: Principal = Depends(require_reviewer),
) -> list[ApprovalRequestOut]:
    items = ApprovalRepository(db).list_approvals(status=approval_status, limit=limit, offset=offset)
    return [_to_out(a) for a in items]


@router.get("/{approval_id}", response_model=ApprovalDetailOut)
def get_approval(
    approval_id: str,
    db: Session = Depends(get_db),
    _: Principal = Depends(require_reviewer),
) -> ApprovalDetailOut:
    item = ApprovalRepository(db).get_by_id(approval_id)
    if item is None:
        raise NotFoundError(f"Approval request '{approval_id}' not found.")
    return _to_detail(item)


@router.post("/{approval_id}/approve", response_model=ApprovalDetailOut)
def approve_request(
    approval_id: str,
    payload: ApprovalDecisionRequest | None = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_reviewer),
) -> ApprovalDetailOut:
    notes = payload.reviewer_notes if payload else ""
    item = ApprovalWorkflow(db).approve(approval_id, principal, reviewer_notes=notes)
    return _to_detail(item)


@router.post("/{approval_id}/reject", response_model=ApprovalDetailOut)
def reject_request(
    approval_id: str,
    payload: ApprovalDecisionRequest | None = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_reviewer),
) -> ApprovalDetailOut:
    notes = payload.reviewer_notes if payload else ""
    item = ApprovalWorkflow(db).reject(approval_id, principal, reviewer_notes=notes)
    return _to_detail(item)


@router.post("/{approval_id}/edit", response_model=ApprovalDetailOut)
def edit_request(
    approval_id: str,
    payload: ApprovalEditRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_reviewer),
) -> ApprovalDetailOut:
    item = ApprovalWorkflow(db).edit(
        approval_id,
        principal,
        amount=payload.amount,
        reason=payload.reason,
        reviewer_notes=payload.reviewer_notes,
        approve=payload.approve,
    )
    return _to_detail(item)
