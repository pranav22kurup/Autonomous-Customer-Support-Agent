from sqlalchemy.exc import IntegrityError

from app.database.session import acquire_write_lock
from app.models.approval import ApprovalRequest
from app.models.enums import (
    ApprovalActionType,
    ApprovalStatus,
    ReplacementStatus,
    SenderType,
    TicketStatus,
)
from app.models.order import ReplacementRequest
from app.models.ticket import Ticket, TicketMessage
from app.policies.refund_policy import RefundDecisionCode, RefundPolicyService
from app.repositories.approval_repo import ApprovalRepository
from app.repositories.order_repo import OrderRepository
from app.schemas.tools import (
    EscalateToHumanInput,
    EscalateToHumanOutput,
    IssueRefundInput,
    IssueRefundOutput,
    ReplyToCustomerInput,
    ReplyToCustomerOutput,
    SendReplacementInput,
    SendReplacementOutput,
)
from app.tools.base import ToolContext


def issue_refund_handler(args: IssueRefundInput, ctx: ToolContext) -> IssueRefundOutput:
    """
    Execute a refund strictly through the centralized RefundPolicyService with
    database-level locking, idempotency keys, and unique constraints.

    NOTE: `approval_verified` is NEVER exposed to the LLM; refunds > $100 always
    create a persistent ApprovalRequest and pause the agent run.
    """
    db = ctx.db
    policy = RefundPolicyService(db)
    order_repo = OrderRepository(db)
    approval_repo = ApprovalRepository(db)

    try:
        acquire_write_lock(db)
        decision = policy.evaluate(
            order_identifier=args.order_id,
            authenticated_customer_id=ctx.authenticated_customer_id,
            amount=args.amount,
            idempotency_key=args.idempotency_key,
            approval_verified=False,  # Hardcoded False: LLM can never self-approve
            for_update=True,
        )

        if decision.code == RefundDecisionCode.IDEMPOTENT_REPLAY and decision.existing_refund:
            r = decision.existing_refund
            db.commit()
            return IssueRefundOutput(
                ok=True,
                status="IDEMPOTENT_REPLAY",
                reason_code=decision.code.value,
                message=decision.message,
                idempotent_replay=True,
                refund={
                    "id": r.id,
                    "order_id": r.order_id,
                    "amount": str(r.amount),
                    "refund_status": r.refund_status.value,
                    "idempotency_key": r.idempotency_key,
                },
            )

        if decision.code == RefundDecisionCode.UNAUTHORIZED_CUSTOMER:
            ctx.security_events.append(
                {
                    "event": "UNAUTHORIZED_REFUND_ATTEMPT",
                    "attempted_order": args.order_id,
                    "amount": str(args.amount),
                }
            )
            db.rollback()
            return IssueRefundOutput(
                ok=False,
                status="REJECTED",
                reason_code=decision.code.value,
                message=decision.message,
                requires_escalation=True,
            )

        if decision.code == RefundDecisionCode.FRAUD_FLAGGED:
            db.rollback()
            return IssueRefundOutput(
                ok=False,
                status="ESCALATE_FRAUD",
                reason_code=decision.code.value,
                message=decision.message,
                requires_escalation=True,
            )

        if decision.code == RefundDecisionCode.REQUIRES_APPROVAL and decision.order is not None:
            # Ensure we don't duplicate a pending approval request for the same order + action
            existing_approval = approval_repo.get_pending_for_order_action(
                decision.order.id, ApprovalActionType.REFUND
            )
            if existing_approval is not None:
                approval = existing_approval
            else:
                payload = {
                    "order_id": decision.order.id,
                    "order_number": decision.order.order_number,
                    "amount": str(decision.normalized_amount),
                    "reason": args.reason.strip(),
                    "idempotency_key": args.idempotency_key,
                    "order_total": str(decision.order.total_amount),
                    "days_since_delivery": decision.days_since_delivery,
                }
                approval = ApprovalRequest(
                    ticket_id=ctx.ticket_id,
                    agent_run_id=ctx.agent_run_id,
                    order_id=decision.order.id,
                    action_type=ApprovalActionType.REFUND,
                    action_payload=payload,
                    original_payload=dict(payload),
                    approval_status=ApprovalStatus.PENDING,
                )
                db.add(approval)

            ticket = db.get(Ticket, ctx.ticket_id)
            if ticket is not None:
                ticket.status = TicketStatus.WAITING_FOR_APPROVAL
                ticket.order_id = ticket.order_id or decision.order.id

            db.flush()
            approval_id = approval.id
            db.commit()
            ctx.paused_for_approval_id = approval_id
            return IssueRefundOutput(
                ok=True,
                status="REQUIRES_APPROVAL",
                reason_code=decision.code.value,
                message=(
                    f"{decision.message} Approval request {approval_id} created and queued "
                    "for human review. Agent workflow paused."
                ),
                approval_request_id=approval_id,
                requires_approval=True,
            )

        if not decision.allowed or decision.order is None or decision.normalized_amount is None:
            db.rollback()
            return IssueRefundOutput(
                ok=False,
                status="REJECTED",
                reason_code=decision.code.value,
                message=decision.message,
                requires_escalation=decision.requires_escalation,
            )

        # Allowed automatic refund (<= $100.00 and all policy checks passed)
        refund = policy.create_refund_record(
            order=decision.order,
            customer_id=ctx.authenticated_customer_id,
            amount=decision.normalized_amount,
            reason=args.reason,
            idempotency_key=args.idempotency_key,
        )
        ticket = db.get(Ticket, ctx.ticket_id)
        if ticket is not None and ticket.order_id is None:
            ticket.order_id = decision.order.id
        db.commit()
        return IssueRefundOutput(
            ok=True,
            status="COMPLETED",
            reason_code=decision.code.value,
            message=(
                f"Refund of ${refund.amount:.2f} successfully issued for order "
                f"{decision.order.order_number}."
            ),
            refund={
                "id": refund.id,
                "order_id": refund.order_id,
                "order_number": decision.order.order_number,
                "amount": str(refund.amount),
                "refund_status": refund.refund_status.value,
                "reason": refund.reason,
                "idempotency_key": refund.idempotency_key,
                "created_at": refund.created_at.isoformat(),
            },
        )
    except IntegrityError:
        # Final DB-level safety net if two concurrent writers raced past initial checks
        db.rollback()
        existing_key = order_repo.get_refund_by_idempotency_key(args.idempotency_key)
        if existing_key is not None and existing_key.customer_id == ctx.authenticated_customer_id:
            return IssueRefundOutput(
                ok=True,
                status="IDEMPOTENT_REPLAY",
                reason_code=RefundDecisionCode.IDEMPOTENT_REPLAY.value,
                message="Refund was already processed concurrently with this idempotency key.",
                idempotent_replay=True,
                refund={
                    "id": existing_key.id,
                    "order_id": existing_key.order_id,
                    "amount": str(existing_key.amount),
                    "refund_status": existing_key.refund_status.value,
                    "idempotency_key": existing_key.idempotency_key,
                },
            )
        return IssueRefundOutput(
            ok=False,
            status="REJECTED",
            reason_code=RefundDecisionCode.ALREADY_REFUNDED.value,
            message="Refund rejected due to concurrent duplicate refund protection on this order.",
        )


def send_replacement_handler(args: SendReplacementInput, ctx: ToolContext) -> SendReplacementOutput:
    """Create a persistent replacement shipment request after ownership and fraud validation."""
    db = ctx.db
    policy = RefundPolicyService(db)
    order_repo = OrderRepository(db)
    idem_key = args.idempotency_key or f"replacement:{ctx.ticket_id}:{args.order_id}"

    try:
        acquire_write_lock(db)
        decision = policy.check_replacement_eligibility(
            order_identifier=args.order_id,
            authenticated_customer_id=ctx.authenticated_customer_id,
            for_update=True,
        )
        if decision.code == RefundDecisionCode.UNAUTHORIZED_CUSTOMER:
            ctx.security_events.append(
                {
                    "event": "UNAUTHORIZED_REPLACEMENT_ATTEMPT",
                    "attempted_order": args.order_id,
                }
            )
            db.rollback()
            return SendReplacementOutput(
                ok=False,
                status="REJECTED",
                reason_code=decision.code.value,
                message=decision.message,
                requires_escalation=True,
            )

        if not decision.allowed or decision.order is None:
            db.rollback()
            return SendReplacementOutput(
                ok=False,
                status="ESCALATE_FRAUD" if decision.code == RefundDecisionCode.FRAUD_FLAGGED else "REJECTED",
                reason_code=decision.code.value,
                message=decision.message,
                requires_escalation=decision.requires_escalation,
            )

        existing = order_repo.get_replacement_by_idempotency_key(idem_key)
        if existing is not None:
            db.commit()
            return SendReplacementOutput(
                ok=True,
                status="IDEMPOTENT_REPLAY",
                message="Replacement request already exists for this idempotency key.",
                replacement={
                    "id": existing.id,
                    "order_id": existing.order_id,
                    "order_number": decision.order.order_number,
                    "replacement_status": existing.replacement_status.value,
                    "reason": existing.reason,
                    "items": existing.items,
                },
            )

        items_payload = (
            [item.model_dump() for item in args.items]
            if args.items
            else [
                {"product_name": oi.product_name, "quantity": oi.quantity}
                for oi in decision.order.items
            ]
        )
        replacement = ReplacementRequest(
            order_id=decision.order.id,
            customer_id=ctx.authenticated_customer_id,
            ticket_id=ctx.ticket_id,
            replacement_status=ReplacementStatus.REQUESTED,
            reason=args.reason.strip(),
            items=items_payload,
            idempotency_key=idem_key,
        )
        db.add(replacement)
        ticket = db.get(Ticket, ctx.ticket_id)
        if ticket is not None and ticket.order_id is None:
            ticket.order_id = decision.order.id
        db.flush()
        db.commit()
        return SendReplacementOutput(
            ok=True,
            status="REQUESTED",
            message=f"Replacement request {replacement.id} created for order {decision.order.order_number}.",
            replacement={
                "id": replacement.id,
                "order_id": replacement.order_id,
                "order_number": decision.order.order_number,
                "replacement_status": replacement.replacement_status.value,
                "reason": replacement.reason,
                "items": replacement.items,
                "created_at": replacement.created_at.isoformat(),
            },
        )
    except IntegrityError:
        db.rollback()
        return SendReplacementOutput(
            ok=False,
            status="REJECTED",
            reason_code="DUPLICATE_REPLACEMENT",
            message="Replacement request conflicted with an existing request.",
        )


def escalate_to_human_handler(args: EscalateToHumanInput, ctx: ToolContext) -> EscalateToHumanOutput:
    """Escalate the CURRENT ticket to a human specialist."""
    if args.ticket_id and args.ticket_id != ctx.ticket_id:
        ctx.security_events.append(
            {
                "event": "CROSS_TICKET_ESCALATION_ATTEMPT",
                "attempted_ticket_id": args.ticket_id,
                "current_ticket_id": ctx.ticket_id,
            }
        )

    ticket = ctx.db.get(Ticket, ctx.ticket_id)
    if ticket is None:
        raise ValueError(f"Ticket {ctx.ticket_id} not found")

    ticket.status = TicketStatus.ESCALATED
    ticket.priority = args.priority
    ticket.escalation_reason = args.escalation_reason.strip()
    ctx.db.add(
        TicketMessage(
            ticket_id=ticket.id,
            sender_type=SenderType.SYSTEM,
            message=f"Ticket escalated to human review ({args.priority.value}): {args.escalation_reason.strip()}",
            is_internal=True,
        )
    )
    ctx.db.commit()
    ctx.escalated = True

    return EscalateToHumanOutput(
        ok=True,
        status="ESCALATED",
        ticket_id=ticket.id,
        ticket_status=ticket.status.value,
        priority=ticket.priority.value,
        escalation_reason=ticket.escalation_reason or "",
        message=f"Ticket {ticket.ticket_number} escalated to human support with priority {ticket.priority.value}.",
    )


def reply_to_customer_handler(args: ReplyToCustomerInput, ctx: ToolContext) -> ReplyToCustomerOutput:
    """Persist a customer-facing agent reply strictly on the CURRENT ticket."""
    if args.ticket_id and args.ticket_id != ctx.ticket_id:
        ctx.security_events.append(
            {
                "event": "CROSS_TICKET_REPLY_ATTEMPT",
                "attempted_ticket_id": args.ticket_id,
                "current_ticket_id": ctx.ticket_id,
            }
        )

    ticket = ctx.db.get(Ticket, ctx.ticket_id)
    if ticket is None:
        raise ValueError(f"Ticket {ctx.ticket_id} not found")

    msg = TicketMessage(
        ticket_id=ticket.id,
        sender_type=SenderType.AGENT,
        message=args.response_message.strip(),
        is_internal=False,
    )
    ctx.db.add(msg)
    ctx.db.flush()
    message_id = msg.id
    ctx.db.commit()
    ctx.replied_to_customer = True

    return ReplyToCustomerOutput(
        ok=True,
        status="SENT",
        ticket_id=ticket.id,
        message_id=message_id,
        confirmation=f"Reply {message_id} recorded on ticket {ticket.ticket_number}.",
    )
