from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.agent import AgentExecutionLog, AgentRun


class AgentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_run_by_id(self, run_id: str, *, include_logs: bool = True) -> AgentRun | None:
        stmt = select(AgentRun).where(AgentRun.id == run_id)
        if include_logs:
            stmt = stmt.options(selectinload(AgentRun.logs))
        return self.db.scalar(stmt)

    def list_runs_for_ticket(self, ticket_id: str) -> list[AgentRun]:
        stmt = (
            select(AgentRun)
            .where(AgentRun.ticket_id == ticket_id)
            .order_by(AgentRun.started_at.desc())
        )
        return list(self.db.scalars(stmt).all())

    def add_log(self, log: AgentExecutionLog) -> AgentExecutionLog:
        self.db.add(log)
        self.db.flush()
        return log
