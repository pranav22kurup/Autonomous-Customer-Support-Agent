from app.models.enums import OrderStatus
from app.repositories.customer_repo import CustomerRepository
from app.repositories.order_repo import OrderRepository
from app.schemas.tools import LookupCustomerInput, LookupCustomerOutput
from app.tools.base import ToolContext


def lookup_customer_handler(args: LookupCustomerInput, ctx: ToolContext) -> LookupCustomerOutput:
    """Retrieve the authenticated customer's profile and a safe summary of their own orders."""
    if args.customer_id and args.customer_id != ctx.authenticated_customer_id:
        ctx.security_events.append(
            {
                "event": "UNAUTHORIZED_CUSTOMER_LOOKUP",
                "attempted_customer_id": args.customer_id,
                "authenticated_customer_id": ctx.authenticated_customer_id,
            }
        )
        return LookupCustomerOutput(
            ok=False,
            status="UNAUTHORIZED",
            error="Access denied: cannot look up another customer's profile.",
        )

    customer_repo = CustomerRepository(ctx.db)
    order_repo = OrderRepository(ctx.db)

    customer = customer_repo.get_by_id(ctx.authenticated_customer_id)
    if customer is None:
        return LookupCustomerOutput(
            ok=False,
            status="NOT_FOUND",
            error="Authenticated customer record was not found.",
        )

    orders = order_repo.list_by_customer(customer.id, limit=15)
    recent_orders = [
        {
            "order_id": o.id,
            "order_number": o.order_number,
            "order_status": o.order_status.value if isinstance(o.order_status, OrderStatus) else str(o.order_status),
            "total_amount": str(o.total_amount),
            "order_date": o.order_date.isoformat(),
            "delivery_date": o.delivery_date.isoformat() if o.delivery_date else None,
        }
        for o in orders
    ]

    return LookupCustomerOutput(
        ok=True,
        status="SUCCESS",
        customer={
            "id": customer.id,
            "name": customer.name,
            "email": customer.email,
            "phone": customer.phone,
            "created_at": customer.created_at.isoformat(),
        },
        recent_orders=recent_orders,
    )
