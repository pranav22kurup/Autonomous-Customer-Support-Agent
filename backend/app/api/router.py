from fastapi import APIRouter

from app.api.routes import (
    agent_runs,
    approvals,
    auth,
    customers,
    dashboard,
    orders,
    tickets,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(customers.router)
api_router.include_router(orders.router)
api_router.include_router(tickets.router)
api_router.include_router(agent_runs.router)
api_router.include_router(approvals.router)
api_router.include_router(dashboard.router)
