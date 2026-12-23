from app.schemas.tools import (
    EscalateToHumanInput,
    EscalateToHumanOutput,
    GetOrderInput,
    GetOrderOutput,
    IssueRefundInput,
    IssueRefundOutput,
    LookupCustomerInput,
    LookupCustomerOutput,
    ReplyToCustomerInput,
    ReplyToCustomerOutput,
    SendReplacementInput,
    SendReplacementOutput,
    TrackShipmentInput,
    TrackShipmentOutput,
)
from app.tools.action_tools import (
    escalate_to_human_handler,
    issue_refund_handler,
    reply_to_customer_handler,
    send_replacement_handler,
)
from app.tools.base import ToolDefinition
from app.tools.customer_tools import lookup_customer_handler
from app.tools.order_tools import get_order_handler, track_shipment_handler


def build_tool_registry() -> dict[str, ToolDefinition]:
    """Return the immutable whitelist of all 7 permitted agent tools."""
    tools = [
        ToolDefinition(
            name="lookup_customer",
            description="Look up the authenticated customer's profile and a summary of their recent orders.",
            input_schema=LookupCustomerInput,
            output_schema=LookupCustomerOutput,
            handler=lookup_customer_handler,
        ),
        ToolDefinition(
            name="get_order",
            description="Retrieve order details, items, masked payment status, shipments, and refund history for an order owned by the authenticated customer.",
            input_schema=GetOrderInput,
            output_schema=GetOrderOutput,
            handler=get_order_handler,
        ),
        ToolDefinition(
            name="track_shipment",
            description="Track carrier, tracking number, shipment status, and delivery dates for an order owned by the authenticated customer.",
            input_schema=TrackShipmentInput,
            output_schema=TrackShipmentOutput,
            handler=track_shipment_handler,
        ),
        ToolDefinition(
            name="issue_refund",
            description=(
                "Request a refund for an order. Backend policy enforces: <= $100 auto-approved, "
                "> $100 queued for human approval, max 30 days since actual delivery, max 1 refund per order, "
                "fraud-flagged orders blocked and must be escalated."
            ),
            input_schema=IssueRefundInput,
            output_schema=IssueRefundOutput,
            handler=issue_refund_handler,
        ),
        ToolDefinition(
            name="send_replacement",
            description="Create a replacement shipment request for an eligible non-fraudulent paid order.",
            input_schema=SendReplacementInput,
            output_schema=SendReplacementOutput,
            handler=send_replacement_handler,
        ),
        ToolDefinition(
            name="escalate_to_human",
            description="Escalate the current ticket to a human support specialist (e.g. fraud, unauthorized request, suspicious input, or unresolved edge case).",
            input_schema=EscalateToHumanInput,
            output_schema=EscalateToHumanOutput,
            handler=escalate_to_human_handler,
        ),
        ToolDefinition(
            name="reply_to_customer",
            description="Send a clear, polite customer-facing response message on the current support ticket.",
            input_schema=ReplyToCustomerInput,
            output_schema=ReplyToCustomerOutput,
            handler=reply_to_customer_handler,
        ),
    ]
    return {t.name: t for t in tools}


TOOL_REGISTRY = build_tool_registry()


def get_tool_schemas() -> list[dict]:
    return [tool.json_schema() for tool in TOOL_REGISTRY.values()]
