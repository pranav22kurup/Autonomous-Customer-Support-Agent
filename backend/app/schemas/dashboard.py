from pydantic import BaseModel


class DashboardMetricsOut(BaseModel):
    total_tickets: int
    open_tickets: int
    in_progress_tickets: int
    waiting_for_approval_tickets: int
    resolved_tickets: int
    escalated_tickets: int
    pending_approvals: int
    total_orders: int
    fraud_flagged_orders: int
    total_refunds_issued: int
    agent_total_runs: int
    agent_success_rate: float
    avg_resolution_time_ms: float
    total_tokens_used: int
