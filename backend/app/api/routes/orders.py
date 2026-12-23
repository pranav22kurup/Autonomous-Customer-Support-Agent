from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.security import Principal
from app.database.session import get_db
from app.repositories.order_repo import OrderRepository
from app.schemas.order import OrderDetailOut

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=list[OrderDetailOut])
def list_orders(
    customer_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    fraud_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[OrderDetailOut]:
    if principal.is_customer:
        if customer_id and customer_id != principal.customer_id:
            raise AuthorizationError("Customers can only view their own orders.")
        effective_customer_id = principal.customer_id
    else:
        effective_customer_id = customer_id

    orders = OrderRepository(db).list_all(
        customer_id=effective_customer_id,
        status=status,
        fraud_only=fraud_only,
        limit=limit,
        offset=offset,
    )
    return [OrderDetailOut.model_validate(o) for o in orders]


@router.get("/{order_identifier}", response_model=OrderDetailOut)
def get_order(
    order_identifier: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> OrderDetailOut:
    order = OrderRepository(db).get_by_id_or_number(order_identifier)
    if order is None:
        raise NotFoundError(f"Order '{order_identifier}' not found.")
    if principal.is_customer and order.customer_id != principal.customer_id:
        raise AuthorizationError("You are not authorized to access another customer's order.")
    return OrderDetailOut.model_validate(order)
