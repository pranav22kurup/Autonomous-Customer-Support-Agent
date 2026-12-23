from sqlalchemy.orm import Session

from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.security import Principal
from app.models.enums import SenderType, TicketPriority, TicketStatus
from app.models.ticket import Ticket, TicketMessage
from app.repositories.customer_repo import CustomerRepository
from app.repositories.order_repo import OrderRepository
from app.repositories.ticket_repo import TicketRepository
from app.schemas.ticket import TicketCreate, TicketMessageCreate


class TicketService:
    def __init__(self, db: Session):
        self.db = db
        self.ticket_repo = TicketRepository(db)
        self.customer_repo = CustomerRepository(db)
        self.order_repo = OrderRepository(db)

    def create_ticket(self, payload: TicketCreate, principal: Principal) -> Ticket:
        if principal.is_customer:
            if payload.customer_id and payload.customer_id != principal.customer_id:
                raise AuthorizationError("Customers can only create tickets for their own account.")
            customer_id = principal.customer_id
        else:
            customer_id = payload.customer_id

        if not customer_id:
            raise NotFoundError("customer_id is required to create a ticket.")

        customer = self.customer_repo.get_by_id(customer_id)
        if customer is None:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        order_id: str | None = None
        order_ref = payload.order_id or payload.order_number
        if order_ref:
            order = self.order_repo.get_by_id_or_number(order_ref)
            if order is not None:
                if order.customer_id != customer.id:
                    # Do NOT attach another customer's order to the ticket; record intent safely
                    if principal.is_customer:
                        raise AuthorizationError(
                            "You are not authorized to link an order belonging to another customer."
                        )
                else:
                    order_id = order.id

        ticket = Ticket(
            ticket_number=self.ticket_repo.next_ticket_number(),
            customer_id=customer.id,
            order_id=order_id,
            subject=payload.subject.strip(),
            status=TicketStatus.OPEN,
            priority=payload.priority,
        )
        self.db.add(ticket)
        self.db.flush()

        self.db.add(
            TicketMessage(
                ticket_id=ticket.id,
                sender_type=SenderType.CUSTOMER,
                message=payload.message.strip(),
                is_internal=False,
            )
        )
        self.db.commit()
        return self.ticket_repo.get_by_id(ticket.id, include_relations=True) or ticket

    def get_ticket_scoped(self, ticket_id: str, principal: Principal) -> Ticket:
        ticket = self.ticket_repo.get_by_id(ticket_id, include_relations=True)
        if ticket is None:
            raise NotFoundError(f"Ticket '{ticket_id}' not found.")
        if principal.is_customer and ticket.customer_id != principal.customer_id:
            raise AuthorizationError("You are not authorized to access this ticket.")
        return ticket

    def list_tickets_scoped(
        self,
        principal: Principal,
        *,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Ticket]:
        customer_filter = principal.customer_id if principal.is_customer else None
        return self.ticket_repo.list_tickets(
            customer_id=customer_filter,
            status=status,
            priority=priority,
            search=search,
            limit=limit,
            offset=offset,
        )

    def add_message(
        self,
        ticket_id: str,
        payload: TicketMessageCreate,
        principal: Principal,
    ) -> TicketMessage:
        ticket = self.get_ticket_scoped(ticket_id, principal)
        if principal.is_customer:
            sender_type = SenderType.CUSTOMER
            is_internal = False
        else:
            sender_type = payload.sender_type or SenderType.HUMAN_AGENT
            is_internal = payload.is_internal

        msg = TicketMessage(
            ticket_id=ticket.id,
            sender_type=sender_type,
            message=payload.message.strip(),
            is_internal=is_internal,
        )
        self.db.add(msg)
        if ticket.status == TicketStatus.RESOLVED and sender_type == SenderType.CUSTOMER:
            ticket.status = TicketStatus.OPEN
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def get_messages_scoped(self, ticket_id: str, principal: Principal) -> list[TicketMessage]:
        self.get_ticket_scoped(ticket_id, principal)
        return self.ticket_repo.get_messages(
            ticket_id,
            include_internal=principal.is_reviewer,
        )
