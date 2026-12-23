from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.llm.base import LLMProvider
from app.agents.llm.factory import create_llm_provider
from app.agents.runner import AgentRunner
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError, PolicyViolationError
from app.core.security import Principal
from app.database.base import utc_now
from app.database.session import acquire_write_lock
from app.models.approval import ApprovalRequest
from app.models.enums import ApprovalActionType, ApprovalStatus, SenderType, TicketStatus
from app.models.ticket import Ticket, TicketMessage
from app.policies.refund_policy import RefundDecisionCode, RefundPolicyService
from app.repositories.approval_repo import ApprovalRepository
from app.repositories.order_repo import OrderRepository


class ApprovalWorkflow:
    """
    Persistent human-in-the-loop approval workflow.

    Survives server restarts because all workflow state is persisted in
    `approval_requests`, `agent_runs.conversation_state`, `refunds`, and `tickets`.
    """

    def __init__(self, db: Session, llm_provider: LLMProvider | None = None):
        self.db = db
        self.llm_provider = llm_provider
        self.approval_repo = ApprovalRepository(db)
        self.order_repo = OrderRepository(db)

    def _require_reviewer(self, principal: Principal) -> None:
        if not principal.is_reviewer:
            raise AuthorizationError("Reviewer or administrator privileges are required for approvals.")

    def _load_pending_approval(self, approval_id: str) -> ApprovalRequest:
        acquire_write_lock(self.db)
        approval = self.approval_repo.get_by_id(approval_id, for_update=True)
        if approval is None:
            raise NotFoundError(f"Approval request '{approval_id}' not found.")
        if approval.approval_status != ApprovalStatus.PENDING:
            raise ConflictError(
                f"Approval request '{approval_id}' has already been reviewed "
                f"(status: {approval.approval_status.value})."
            )
        return approval

    def approve(
        self,
        approval_id: str,
        principal: Principal,
        *,
        reviewer_notes: str = "",
        was_edited: bool = False,
    ) -> ApprovalRequest:
        self._require_reviewer(principal)
        approval = self._load_pending_approval(approval_id)
        ticket = self.db.get(Ticket, approval.ticket_id)
        if ticket is None:
            raise NotFoundError("Associated ticket not found.")

        if approval.action_type != ApprovalActionType.REFUND:
            raise ConflictError(f"Unsupported approval action type: {approval.action_type.value}")

        payload = dict(approval.action_payload or {})
        order_identifier = str(payload.get("order_id") or payload.get("order_number") or "")
        amount = Decimal(str(payload.get("amount", "0"))).quantize(Decimal("0.01"))
        reason = str(payload.get("reason") or "Approved refund request")
        # Bind idempotency key to the approval request so re-invocation can never double-refund
        idem_key = str(payload.get("idempotency_key") or f"approval:{approval.id}")

        policy = RefundPolicyService(self.db)
        try:
            decision = policy.evaluate(
                order_identifier=order_identifier,
                authenticated_customer_id=ticket.customer_id,
                amount=amount,
                idempotency_key=idem_key,
                approval_verified=True,  # Verified persisted human approval path
                for_update=True,
            )

            # Policy revalidation failed after approval wait (e.g., concurrent refund or fraud flag)
            if not decision.allowed or decision.order is None:
                approval.approval_status = ApprovalStatus.REJECTED
                approval.reviewer_id = principal.subject
                approval.reviewer_notes = (
                    f"{reviewer_notes.strip()} [Auto-blocked on policy revalidation: {decision.message}]"
                ).strip()
                approval.reviewed_at = utc_now()
                self.db.add(
                    TicketMessage(
                        ticket_id=ticket.id,
                        sender_type=SenderType.SYSTEM,
                        message=(
                            f"Approval blocked by refund policy revalidation ({decision.code.value}): "
                            f"{decision.message}"
                        ),
                        is_internal=True,
                    )
                )
                self.db.commit()
                self._resume_run(
                    approval=approval,
                    outcome={
                        "approved": False,
                        "order_number": decision.order.order_number if decision.order else order_identifier,
                        "amount": str(amount),
                        "reviewer_notes": decision.message,
                        "policy_code": decision.code.value,
                    },
                )
                raise PolicyViolationError(
                    f"Refund blocked on policy revalidation: {decision.message}",
                    code=decision.code.value,
                )

            if decision.code == RefundDecisionCode.IDEMPOTENT_REPLAY and decision.existing_refund is not None:
                refund = decision.existing_refund
            else:
                refund = policy.create_refund_record(
                    order=decision.order,
                    customer_id=ticket.customer_id,
                    amount=decision.normalized_amount or amount,
                    reason=reason,
                    idempotency_key=idem_key,
                )

            orig = approval.original_payload or {}
            effective_edited = was_edited or (
                str(payload.get("amount")) != str(orig.get("amount"))
                or str(payload.get("reason")) != str(orig.get("reason"))
            )
            approval.approval_status = (
                ApprovalStatus.EDITED_APPROVED if effective_edited else ApprovalStatus.APPROVED
            )
            approval.reviewer_id = principal.subject
            approval.reviewer_notes = reviewer_notes.strip() or None
            approval.reviewed_at = utc_now()
            approval.action_payload = {
                **payload,
                "executed_refund_id": refund.id,
                "executed_amount": str(refund.amount),
            }
            self.db.add(
                TicketMessage(
                    ticket_id=ticket.id,
                    sender_type=SenderType.SYSTEM,
                    message=(
                        f"Human reviewer {principal.display_name or principal.subject} "
                        f"{'edited and approved' if effective_edited else 'approved'} refund of "
                        f"${refund.amount:.2f} (Refund ID: {refund.id})."
                    ),
                    is_internal=True,
                )
            )
            order_number = decision.order.order_number
            refund_amount_str = str(refund.amount)
            refund_id = refund.id
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                "Duplicate refund prevented by database constraint during approval execution."
            ) from exc

        # Resume persisted agent workflow AFTER financial commit so LLM errors never duplicate refunds
        self._resume_run(
            approval=approval,
            outcome={
                "approved": True,
                "was_edited": effective_edited,
                "refund_id": refund_id,
                "order_number": order_number,
                "amount": refund_amount_str,
                "reviewer_notes": reviewer_notes.strip(),
            },
        )
        return self.approval_repo.get_by_id(approval_id) or approval

    def edit(
        self,
        approval_id: str,
        principal: Principal,
        *,
        amount: Decimal | None = None,
        reason: str | None = None,
        reviewer_notes: str = "",
        approve: bool = True,
    ) -> ApprovalRequest:
        self._require_reviewer(principal)
        approval = self._load_pending_approval(approval_id)
        ticket = self.db.get(Ticket, approval.ticket_id)
        if ticket is None:
            raise NotFoundError("Associated ticket not found.")

        payload = dict(approval.action_payload or {})
        if amount is not None:
            normalized = amount.quantize(Decimal("0.01"))
            # Validate edited amount against order total via policy before storing
            order_identifier = str(payload.get("order_id") or payload.get("order_number") or "")
            order = self.order_repo.get_by_id_or_number(order_identifier)
            if order is None:
                raise NotFoundError(f"Order '{order_identifier}' not found.")
            if normalized <= Decimal("0.00") or normalized > order.total_amount:
                raise PolicyViolationError(
                    f"Edited refund amount ${normalized:.2f} must be between $0.01 and ${order.total_amount:.2f}.",
                    code="INVALID_EDITED_AMOUNT",
                )
            payload["amount"] = str(normalized)

        if reason is not None:
            payload["reason"] = reason.strip()

        approval.action_payload = payload
        if reviewer_notes:
            approval.reviewer_notes = reviewer_notes.strip()
        self.db.commit()

        if approve:
            return self.approve(
                approval_id,
                principal,
                reviewer_notes=reviewer_notes,
                was_edited=True,
            )
        return self.approval_repo.get_by_id(approval_id) or approval

    def reject(
        self,
        approval_id: str,
        principal: Principal,
        *,
        reviewer_notes: str = "",
    ) -> ApprovalRequest:
        self._require_reviewer(principal)
        approval = self._load_pending_approval(approval_id)
        ticket = self.db.get(Ticket, approval.ticket_id)
        if ticket is None:
            raise NotFoundError("Associated ticket not found.")

        payload = dict(approval.action_payload or {})
        approval.approval_status = ApprovalStatus.REJECTED
        approval.reviewer_id = principal.subject
        approval.reviewer_notes = reviewer_notes.strip() or "Request rejected by human reviewer."
        approval.reviewed_at = utc_now()
        self.db.add(
            TicketMessage(
                ticket_id=ticket.id,
                sender_type=SenderType.SYSTEM,
                message=(
                    f"Human reviewer {principal.display_name or principal.subject} rejected "
                    f"refund request. Notes: {approval.reviewer_notes}"
                ),
                is_internal=True,
            )
        )
        self.db.commit()

        self._resume_run(
            approval=approval,
            outcome={
                "approved": False,
                "order_number": payload.get("order_number", ""),
                "amount": str(payload.get("amount", "")),
                "reviewer_notes": approval.reviewer_notes,
            },
        )
        return self.approval_repo.get_by_id(approval_id) or approval

    def _resume_run(self, *, approval: ApprovalRequest, outcome: dict) -> None:
        provider = self.llm_provider or create_llm_provider()
        runner = AgentRunner(self.db, provider)
        runner.resume_after_approval(
            agent_run_id=approval.agent_run_id,
            approval_outcome=outcome,
        )
