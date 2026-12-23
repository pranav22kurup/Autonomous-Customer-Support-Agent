from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_reviewer
from app.core.security import Principal
from app.database.session import get_db
from app.schemas.dashboard import DashboardMetricsOut
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/metrics", response_model=DashboardMetricsOut)
def get_dashboard_metrics(
    db: Session = Depends(get_db),
    _: Principal = Depends(require_reviewer),
) -> DashboardMetricsOut:
    return DashboardService(db).get_metrics()
