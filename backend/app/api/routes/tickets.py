from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.security import Principal
from app.database.session import get_db
from app.models.enums import TicketPriority, TicketStatus
from app.models.ticket import Ticket
from app.repositories.agent_repo import AgentRepository
from app.schemas.agent import AgentRunDetailOut, AgentRunSummaryOut
from app.schemas.customer import CustomerOut
from app.schemas.order import OrderDetailOut
from app.schemas.ticket import (
    TicketCreate,
    TicketDetailOut,
    TicketMessageCreate,
    TicketMessageOut,
    TicketSummaryOut,
)
from app.services.ticket_service import TicketService
from app.workflows.ticket_workflow import TicketWorkflow

router = APIRouter(prefix="/tickets", tags=["tickets"])


def _to_summary(ticket: Ticket) -> TicketSummaryOut:
    return TicketSummaryOut(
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


def _to_detail(ticket: Ticket, principal: Principal) -> TicketDetailOut:
    messages = [
        TicketMessageOut.model_validate(m)
        for m in ticket.messages
        if principal.is_reviewer or not m.is_internal
    ]
    return TicketDetailOut(
        **_to_summary(ticket).model_dump(),
        customer=CustomerOut.model_validate(ticket.customer) if ticket.customer else None,
        order=OrderDetailOut.model_validate(ticket.order) if ticket.order else None,
        messages=messages,
    )


@router.post("", response_model=TicketDetailOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> TicketDetailOut:
    service = TicketService(db)
    ticket = service.create_ticket(payload, principal)
    if payload.auto_process:
        TicketWorkflow(db).process_ticket(ticket.id, principal)
        ticket = service.get_ticket_scoped(ticket.id, principal)
    return _to_detail(ticket, principal)


@router.get("", response_model=list[TicketSummaryOut])
def list_tickets(
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    priority: TicketPriority | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[TicketSummaryOut]:
    tickets = TicketService(db).list_tickets_scoped(
        principal,
        status=ticket_status,
        priority=priority,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [_to_summary(t) for t in tickets]


@router.get("/{ticket_id}", response_model=TicketDetailOut)
def get_ticket(
    ticket_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> TicketDetailOut:
    ticket = TicketService(db).get_ticket_scoped(ticket_id, principal)
    return _to_detail(ticket, principal)


@router.post(
    "/{ticket_id}/messages",
    response_model=TicketMessageOut,
    status_code=status.HTTP_201_CREATED,
)
def post_message(
    ticket_id: str,
    payload: TicketMessageCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> TicketMessageOut:
    msg = TicketService(db).add_message(ticket_id, payload, principal)
    return TicketMessageOut.model_validate(msg)


@router.get("/{ticket_id}/messages", response_model=list[TicketMessageOut])
def list_messages(
    ticket_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[TicketMessageOut]:
    messages = TicketService(db).get_messages_scoped(ticket_id, principal)
    return [TicketMessageOut.model_validate(m) for m in messages]


@router.post("/{ticket_id}/process", response_model=AgentRunDetailOut)
def process_ticket(
    ticket_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> AgentRunDetailOut:
    run = TicketWorkflow(db).process_ticket(ticket_id, principal)
    hydrated = AgentRepository(db).get_run_by_id(run.id, include_logs=True)
    return AgentRunDetailOut.model_validate(hydrated or run)


@router.get("/{ticket_id}/runs", response_model=list[AgentRunSummaryOut])
def list_ticket_runs(
    ticket_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[AgentRunSummaryOut]:
    TicketService(db).get_ticket_scoped(ticket_id, principal)
    runs = AgentRepository(db).list_runs_for_ticket(ticket_id)
    return [AgentRunSummaryOut.model_validate(r) for r in runs]
