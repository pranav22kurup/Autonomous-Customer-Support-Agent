from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.agent import AgentRun
from app.models.approval import ApprovalRequest
from app.models.enums import AgentRunStatus, ApprovalStatus, RefundStatus, TicketStatus
from app.models.order import Order, Refund
from app.models.ticket import Ticket
from app.schemas.dashboard import DashboardMetricsOut


class DashboardService:
    def __init__(self, db: Session):
        self.db = db

    def get_metrics(self) -> DashboardMetricsOut:
        status_rows = self.db.execute(
            select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
        ).all()
        counts = {status: count for status, count in status_rows}
        total_tickets = sum(counts.values())

        pending_approvals = (
            self.db.scalar(
                select(func.count(ApprovalRequest.id)).where(
                    ApprovalRequest.approval_status == ApprovalStatus.PENDING
                )
            )
            or 0
        )
        total_orders = self.db.scalar(select(func.count(Order.id))) or 0
        fraud_flagged_orders = (
            self.db.scalar(select(func.count(Order.id)).where(Order.fraud_flag.is_(True))) or 0
        )
        total_refunds = (
            self.db.scalar(
                select(func.count(Refund.id)).where(Refund.refund_status == RefundStatus.COMPLETED)
            )
            or 0
        )

        total_runs = self.db.scalar(select(func.count(AgentRun.id))) or 0
        successful_runs = (
            self.db.scalar(
                select(func.count(AgentRun.id)).where(
                    AgentRun.run_status.in_(
                        [
                            AgentRunStatus.COMPLETED,
                            AgentRunStatus.ESCALATED,
                            AgentRunStatus.PAUSED_FOR_APPROVAL,
                        ]
                    )
                )
            )
            or 0
        )
        avg_ms = (
            self.db.scalar(
                select(func.avg(AgentRun.execution_time_ms)).where(
                    AgentRun.completed_at.is_not(None)
                )
            )
            or 0.0
        )
        total_tokens = self.db.scalar(select(func.sum(AgentRun.total_tokens))) or 0

        success_rate = round((successful_runs / total_runs) * 100, 1) if total_runs > 0 else 0.0

        return DashboardMetricsOut(
            total_tickets=total_tickets,
            open_tickets=counts.get(TicketStatus.OPEN, 0),
            in_progress_tickets=counts.get(TicketStatus.IN_PROGRESS, 0),
            waiting_for_approval_tickets=counts.get(TicketStatus.WAITING_FOR_APPROVAL, 0),
            resolved_tickets=counts.get(TicketStatus.RESOLVED, 0),
            escalated_tickets=counts.get(TicketStatus.ESCALATED, 0),
            pending_approvals=pending_approvals,
            total_orders=total_orders,
            fraud_flagged_orders=fraud_flagged_orders,
            total_refunds_issued=total_refunds,
            agent_total_runs=total_runs,
            agent_success_rate=success_rate,
            avg_resolution_time_ms=round(float(avg_ms), 1),
            total_tokens_used=int(total_tokens),
        )
