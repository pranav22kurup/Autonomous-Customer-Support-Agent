from sqlalchemy.orm import Session

from app.agents.llm.base import LLMProvider
from app.agents.llm.factory import create_llm_provider
from app.agents.runner import AgentRunner
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.core.security import Principal
from app.models.agent import AgentRun
from app.models.enums import TicketStatus
from app.repositories.ticket_repo import TicketRepository


class TicketWorkflow:
    """Coordinates processing a support ticket through the autonomous agent loop."""

    def __init__(self, db: Session, llm_provider: LLMProvider | None = None):
        self.db = db
        self.llm_provider = llm_provider
        self.ticket_repo = TicketRepository(db)

    def process_ticket(self, ticket_id: str, principal: Principal) -> AgentRun:
        ticket = self.ticket_repo.get_by_id(ticket_id, include_relations=False)
        if ticket is None:
            raise NotFoundError(f"Ticket '{ticket_id}' not found.")

        if principal.is_customer and ticket.customer_id != principal.customer_id:
            raise AuthorizationError("You are not authorized to process this ticket.")

        if ticket.status == TicketStatus.WAITING_FOR_APPROVAL:
            raise ConflictError(
                "Ticket is currently paused waiting for human approval. "
                "Resolve the pending approval request to resume execution."
            )

        provider = self.llm_provider or create_llm_provider()
        runner = AgentRunner(self.db, provider)
        return runner.run_ticket(ticket.id)
