from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer


class CustomerRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, customer_id: str) -> Customer | None:
        return self.db.get(Customer, customer_id)

    def get_by_email(self, email: str) -> Customer | None:
        return self.db.scalar(select(Customer).where(Customer.email == email.strip().lower()))

    def list_all(self, limit: int = 100, offset: int = 0) -> list[Customer]:
        stmt = select(Customer).order_by(Customer.created_at.asc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())
