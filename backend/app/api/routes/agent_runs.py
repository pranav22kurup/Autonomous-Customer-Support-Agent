from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.security import Principal
from app.database.session import get_db
from app.models.ticket import Ticket
from app.repositories.agent_repo import AgentRepository
from app.schemas.agent import AgentRunDetailOut

router = APIRouter(prefix="/agent-runs", tags=["agent-runs"])


@router.get("/{run_id}", response_model=AgentRunDetailOut)
def get_agent_run(
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> AgentRunDetailOut:
    run = AgentRepository(db).get_run_by_id(run_id, include_logs=True)
    if run is None:
        raise NotFoundError(f"Agent run '{run_id}' not found.")
    if principal.is_customer:
        ticket = db.get(Ticket, run.ticket_id)
        if ticket is None or ticket.customer_id != principal.customer_id:
            raise AuthorizationError("You are not authorized to view this agent run.")
    return AgentRunDetailOut.model_validate(run)
