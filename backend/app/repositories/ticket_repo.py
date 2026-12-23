from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import TicketPriority, TicketStatus
from app.models.order import Order
from app.models.ticket import Ticket, TicketMessage


class TicketRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, ticket_id: str, *, include_relations: bool = True) -> Ticket | None:
        stmt = select(Ticket).where(Ticket.id == ticket_id)
        if include_relations:
            stmt = stmt.options(
                selectinload(Ticket.customer),
                selectinload(Ticket.order).selectinload(Order.items),
                selectinload(Ticket.order).selectinload(Order.shipments),
                selectinload(Ticket.order).selectinload(Order.payments),
                selectinload(Ticket.order).selectinload(Order.refunds),
                selectinload(Ticket.order).selectinload(Order.replacements),
                selectinload(Ticket.messages),
            )
        return self.db.scalar(stmt)

    def list_tickets(
        self,
        *,
        customer_id: str | None = None,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Ticket]:
        stmt = select(Ticket).options(
            selectinload(Ticket.customer),
            selectinload(Ticket.order),
        )
        if customer_id:
            stmt = stmt.where(Ticket.customer_id == customer_id)
        if status:
            stmt = stmt.where(Ticket.status == status)
        if priority:
            stmt = stmt.where(Ticket.priority == priority)
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where((Ticket.subject.ilike(like)) | (Ticket.ticket_number.ilike(like)))
        stmt = stmt.order_by(Ticket.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())

    def get_messages(self, ticket_id: str, *, include_internal: bool = True) -> list[TicketMessage]:
        stmt = select(TicketMessage).where(TicketMessage.ticket_id == ticket_id)
        if not include_internal:
            stmt = stmt.where(TicketMessage.is_internal.is_(False))
        stmt = stmt.order_by(TicketMessage.created_at.asc(), TicketMessage.id.asc())
        return list(self.db.scalars(stmt).all())

    def next_ticket_number(self) -> str:
        count = self.db.scalar(select(func.count(Ticket.id))) or 0
        candidate_num = 1001 + count
        while self.db.scalar(select(Ticket.id).where(Ticket.ticket_number == f"TKT-{candidate_num}")):
            candidate_num += 1
        return f"TKT-{candidate_num}"
