from datetime import datetime

from app.schemas.common import ORMModel


class CustomerOut(ORMModel):
    id: str
    name: str
    email: str
    phone: str
    created_at: datetime
