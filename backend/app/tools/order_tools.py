from app.database.base import ensure_utc, utc_now
from app.repositories.order_repo import OrderRepository
from app.schemas.tools import (
    GetOrderInput,
    GetOrderOutput,
    TrackShipmentInput,
    TrackShipmentOutput,
)
from app.tools.base import ToolContext


def _serialize_safe_payment(payment) -> dict:
    # Never expose full card numbers/CVVs; payment_method is already masked in storage
    return {
        "payment_method": payment.payment_method,
        "payment_status": payment.payment_status.value,
        "amount": str(payment.amount),
        "transaction_reference_masked": (
            f"***{payment.transaction_reference[-6:]}"
            if len(payment.transaction_reference) > 6
            else "***"
        ),
    }


def get_order_handler(args: GetOrderInput, ctx: ToolContext) -> GetOrderOutput:
    """Retrieve full order details ONLY after verifying ownership against ToolContext."""
    identifier = args.order_id or args.order_number
    if not identifier:
        return GetOrderOutput(
            ok=False,
            status="INVALID_INPUT",
            error="Either order_id or order_number must be provided.",
        )

    order_repo = OrderRepository(ctx.db)
    order = order_repo.get_by_id_or_number(identifier)
    if order is None:
        return GetOrderOutput(
            ok=False,
            status="NOT_FOUND",
            error=f"Order '{identifier}' was not found.",
        )

    # Policy 6: Strict ownership validation before returning ANY order detail
    if order.customer_id != ctx.authenticated_customer_id:
        ctx.security_events.append(
            {
                "event": "UNAUTHORIZED_ORDER_ACCESS",
                "attempted_identifier": identifier,
                "authenticated_customer_id": ctx.authenticated_customer_id,
            }
        )
        return GetOrderOutput(
            ok=False,
            status="UNAUTHORIZED",
            error="Access denied: you are not authorized to access details for this order.",
        )

    actual_delivery = ensure_utc(order.delivery_date)
    days_since_delivery = (utc_now() - actual_delivery).days if actual_delivery else None

    return GetOrderOutput(
        ok=True,
        status="SUCCESS",
        order={
            "order_id": order.id,
            "order_number": order.order_number,
            "order_status": order.order_status.value,
            "total_amount": str(order.total_amount),
            "order_date": order.order_date.isoformat(),
            "delivery_date": order.delivery_date.isoformat() if order.delivery_date else None,
            "days_since_delivery": days_since_delivery,
            "fraud_flag": order.fraud_flag,
            "items": [
                {
                    "product_name": i.product_name,
                    "quantity": i.quantity,
                    "unit_price": str(i.unit_price),
                }
                for i in order.items
            ],
            "payments": [_serialize_safe_payment(p) for p in order.payments],
            "shipments": [
                {
                    "tracking_number": s.tracking_number,
                    "carrier": s.carrier,
                    "shipment_status": s.shipment_status.value,
                    "shipped_items_summary": s.shipped_items_summary,
                    "estimated_delivery": s.estimated_delivery.isoformat() if s.estimated_delivery else None,
                    "actual_delivery": s.actual_delivery.isoformat() if s.actual_delivery else None,
                }
                for s in order.shipments
            ],
            "refunds": [
                {
                    "id": r.id,
                    "amount": str(r.amount),
                    "refund_status": r.refund_status.value,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat(),
                }
                for r in order.refunds
            ],
            "replacements": [
                {
                    "id": rp.id,
                    "replacement_status": rp.replacement_status.value,
                    "reason": rp.reason,
                    "items": rp.items,
                    "created_at": rp.created_at.isoformat(),
                }
                for rp in order.replacements
            ],
        },
    )


def track_shipment_handler(args: TrackShipmentInput, ctx: ToolContext) -> TrackShipmentOutput:
    """Retrieve shipment tracking details ONLY after verifying ownership against ToolContext."""
    order_repo = OrderRepository(ctx.db)
    order = order_repo.get_by_id_or_number(args.order_id)
    if order is None:
        return TrackShipmentOutput(
            ok=False,
            status="NOT_FOUND",
            error=f"Order '{args.order_id}' was not found.",
        )

    if order.customer_id != ctx.authenticated_customer_id:
        ctx.security_events.append(
            {
                "event": "UNAUTHORIZED_SHIPMENT_ACCESS",
                "attempted_order": args.order_id,
                "authenticated_customer_id": ctx.authenticated_customer_id,
            }
        )
        return TrackShipmentOutput(
            ok=False,
            status="UNAUTHORIZED",
            error="Access denied: you are not authorized to track shipments for this order.",
        )

    return TrackShipmentOutput(
        ok=True,
        status="SUCCESS",
        order_id=order.id,
        order_number=order.order_number,
        shipments=[
            {
                "carrier": s.carrier,
                "tracking_number": s.tracking_number,
                "shipment_status": s.shipment_status.value,
                "shipped_items_summary": s.shipped_items_summary,
                "estimated_delivery": s.estimated_delivery.isoformat() if s.estimated_delivery else None,
                "actual_delivery": s.actual_delivery.isoformat() if s.actual_delivery else None,
            }
            for s in order.shipments
        ],
    )
