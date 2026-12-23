from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal, require_reviewer
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.security import Principal
from app.database.session import get_db
from app.repositories.customer_repo import CustomerRepository
from app.schemas.customer import CustomerOut

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=list[CustomerOut])
def list_customers(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: Principal = Depends(require_reviewer),
) -> list[CustomerOut]:
    repo = CustomerRepository(db)
    return [CustomerOut.model_validate(c) for c in repo.list_all(limit=limit, offset=offset)]


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> CustomerOut:
    if principal.is_customer and principal.customer_id != customer_id:
        raise AuthorizationError("You are not authorized to access another customer's profile.")
    customer = CustomerRepository(db).get_by_id(customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' not found.")
    return CustomerOut.model_validate(customer)
