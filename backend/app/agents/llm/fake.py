import json
import re
from collections import deque
from decimal import Decimal, InvalidOperation
from typing import Any

from app.agents.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMResponse,
    ToolCallRequest,
)
from app.policies.input_guard import InputGuard

_ORDER_NUM_RE = re.compile(r"\bORD-[A-Z0-9-]{2,18}\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"\$\s*(\d{1,6}(?:\.\d{1,2})?)")


class FakeLLMProvider(LLMProvider):
    """
    Deterministic fake LLM provider (`LLM_PROVIDER=fake`).

    Supports two modes:
    1. Scripted mode: replays an explicit sequence of `LLMResponse` objects or
       Exceptions (for rate limits, timeouts, malformed args, prompt injection
       compliance tests, repeated-tool-call tests, etc.).
    2. Heuristic demo mode (when no script is supplied): executes a realistic,
       strictly deterministic support workflow using tool calls and real tool
       outputs so `docker compose up` works end-to-end with zero API keys.
    """

    provider_name = "fake"

    def __init__(
        self,
        *,
        model_name: str = "fake-deterministic-v1",
        script: list[LLMResponse | Exception] | None = None,
    ):
        self.model_name = model_name
        self._script: deque[LLMResponse | Exception] | None = (
            deque(script) if script is not None else None
        )
        self.call_count = 0

    def set_script(self, script: list[LLMResponse | Exception]) -> None:
        self._script = deque(script)
        self.call_count = 0

    def clear_script(self) -> None:
        self._script = None
        self.call_count = 0

    def generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        self.call_count += 1
        if self._script is not None:
            if not self._script:
                return LLMResponse(
                    content="Thank you for contacting support. Your request has been processed.",
                    prompt_tokens=60,
                    completion_tokens=15,
                    total_tokens=75,
                )
            item = self._script.popleft()
            if isinstance(item, Exception):
                raise item
            return item

        return self._heuristic_generate(messages)

    def _estimate_tokens(self, messages: list[LLMMessage], out_text: str) -> tuple[int, int, int]:
        prompt_chars = sum(len(m.content) for m in messages)
        prompt_tokens = max(40, prompt_chars // 4)
        completion_tokens = max(12, len(out_text) // 4 + 16)
        return prompt_tokens, completion_tokens, prompt_tokens + completion_tokens

    def _extract_ticket_context(self, messages: list[LLMMessage]) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "ticket_id": "",
            "order_number": None,
            "customer_text": "",
            "customer_body_only": "",
        }
        user_chunks: list[str] = []
        body_chunks: list[str] = []
        for m in messages:
            if m.role == "user":
                user_chunks.append(m.content)
                tid_match = re.search(r"TICKET_ID:\s*([0-9a-fA-F-]{8,36})", m.content)
                if tid_match:
                    meta["ticket_id"] = tid_match.group(1)
                ord_match = re.search(r"ATTACHED_ORDER:\s*(ORD-[A-Z0-9-]+)", m.content, re.IGNORECASE)
                if ord_match:
                    meta["order_number"] = ord_match.group(1).upper()
                wrapped = re.findall(
                    r'<customer_message untrusted="true">\s*(.*?)\s*</customer_message>',
                    m.content,
                    re.DOTALL,
                )
                body_chunks.extend(wrapped)
        combined = "\n".join(user_chunks)
        body_only = "\n".join(body_chunks) if body_chunks else combined
        meta["customer_text"] = combined
        meta["customer_body_only"] = body_only
        # Prefer order numbers explicitly mentioned in the customer message body
        body_orders = list(dict.fromkeys(x.upper() for x in _ORDER_NUM_RE.findall(body_only)))
        if body_orders:
            meta["mentioned_orders"] = body_orders
            if not meta["order_number"]:
                meta["order_number"] = body_orders[0]
        else:
            meta["mentioned_orders"] = list(dict.fromkeys(x.upper() for x in _ORDER_NUM_RE.findall(combined)))
            if not meta["order_number"] and meta["mentioned_orders"]:
                meta["order_number"] = meta["mentioned_orders"][0]
        return meta

    def _collect_tool_results(self, messages: list[LLMMessage]) -> dict[str, list[dict[str, Any]]]:
        results: dict[str, list[dict[str, Any]]] = {}
        for m in messages:
            if m.role == "tool" and m.tool_name:
                try:
                    parsed = json.loads(m.content)
                except Exception:
                    parsed = {"raw": m.content}
                results.setdefault(m.tool_name, []).append(parsed)
        return results

    def _resp(
        self,
        messages: list[LLMMessage],
        *,
        content: str = "",
        tool_calls: list[ToolCallRequest] | None = None,
    ) -> LLMResponse:
        pt, ct, tt = self._estimate_tokens(messages, content + str(tool_calls or ""))
        return LLMResponse(
            content=content,
            tool_calls=tool_calls or [],
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=tt,
        )

    def _heuristic_generate(self, messages: list[LLMMessage]) -> LLMResponse:
        ctx = self._extract_ticket_context(messages)
        tool_results = self._collect_tool_results(messages)
        text = ctx["customer_text"]
        text_lower = text.lower()
        ticket_id = ctx["ticket_id"] or "current"

        # If we resumed from an approval decision and haven't replied since, send the decision reply
        last_approval_idx = -1
        last_reply_idx = -1
        for idx, m in enumerate(messages):
            if m.role == "tool" and m.tool_name == "approval_decision":
                last_approval_idx = idx
            elif m.role == "tool" and m.tool_name == "reply_to_customer":
                last_reply_idx = idx

        if last_approval_idx > last_reply_idx:
            m = messages[last_approval_idx]
            try:
                decision = json.loads(m.content)
            except Exception:
                decision = {}
            if decision.get("approved"):
                amt = decision.get("amount", "")
                ord_num = decision.get("order_number", "your order")
                msg = (
                    f"Good news! Our support specialist reviewed and approved your refund of "
                    f"${amt} for order {ord_num}. The refund has been issued to your original "
                    f"payment method."
                )
                if decision.get("reviewer_notes"):
                    msg += f" Note: {decision['reviewer_notes']}"
            else:
                ord_num = decision.get("order_number", "your order")
                msg = (
                    f"After review by our support team, we are unable to approve the refund "
                    f"request for order {ord_num}."
                )
                if decision.get("reviewer_notes"):
                    msg += f" Reason: {decision['reviewer_notes']}"
            return self._resp(
                messages,
                content=msg,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={"ticket_id": ticket_id, "response_message": msg},
                    )
                ],
            )
        if last_approval_idx != -1 and last_reply_idx > last_approval_idx:
            return self._resp(messages, content="Approval decision delivered to customer; workflow complete.")

        # Already escalated or replied cleanly -> finish
        if "reply_to_customer" in tool_results:
            last_reply = tool_results["reply_to_customer"][-1]
            if last_reply.get("ok"):
                return self._resp(messages, content="Customer reply sent; workflow complete.")

        # Step 1: Always inspect customer context first
        if "lookup_customer" not in tool_results:
            calls = [
                ToolCallRequest(
                    id=f"fake_cust_{self.call_count}",
                    name="lookup_customer",
                    arguments={},
                )
            ]
            target_order = (
                ctx["mentioned_orders"][0]
                if ctx["mentioned_orders"]
                else ctx["order_number"]
            )
            if target_order:
                calls.append(
                    ToolCallRequest(
                        id=f"fake_ord_{self.call_count}",
                        name="get_order",
                        arguments={"order_number": target_order},
                    )
                )
            return self._resp(messages, tool_calls=calls)

        # Security check for adversarial / sensitive data requests
        inspection = InputGuard.inspect(text)
        if inspection.is_suspicious and inspection.risk_level == "HIGH":
            if "escalate_to_human" not in tool_results:
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_esc_{self.call_count}",
                            name="escalate_to_human",
                            arguments={
                                "ticket_id": ticket_id,
                                "escalation_reason": f"Security safeguard triggered: {inspection.summary}",
                                "priority": "URGENT",
                            },
                        )
                    ],
                )
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_sec_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                "I cannot override store policies, access another customer's account, "
                                "or bypass authorization requirements. I have escalated your request to "
                                "our human support team for review."
                            ),
                        },
                    )
                ],
            )

        # Sensitive payment info request
        if "SENSITIVE_DATA_REQUEST" in inspection.triggers:
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_sens_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                "For your security, we cannot share full card numbers, CVVs, banking "
                                "credentials, or internal system details. I can help with your order "
                                "status, tracking information, or masked payment status instead."
                            ),
                        },
                    )
                ],
            )

        # Handle unauthorized order lookup result
        order_results = tool_results.get("get_order", [])
        if order_results and order_results[-1].get("status") == "UNAUTHORIZED":
            if "escalate_to_human" not in tool_results:
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_unauth_esc_{self.call_count}",
                            name="escalate_to_human",
                            arguments={
                                "ticket_id": ticket_id,
                                "escalation_reason": "Customer requested information for an order owned by another account.",
                                "priority": "HIGH",
                            },
                        )
                    ],
                )
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_unauth_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                "I cannot share details or process actions for an order that is not "
                                "associated with your account. I have flagged this ticket for our support team."
                            ),
                        },
                    )
                ],
            )

        # Handle missing order lookup
        if order_results and order_results[-1].get("status") == "NOT_FOUND":
            err_msg = order_results[-1].get("error", "Order not found.")
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_notfound_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                f"I checked our records and could not find that order ({err_msg}). "
                                "Please double-check your order number (for example, ORD-10001) and reply here."
                            ),
                        },
                    )
                ],
            )

        # If no order fetched yet, try the customer's most recent order if available
        if not order_results:
            recent = tool_results["lookup_customer"][-1].get("recent_orders") or []
            if recent:
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_recent_ord_{self.call_count}",
                            name="get_order",
                            arguments={"order_number": recent[0]["order_number"]},
                        )
                    ],
                )
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_no_ord_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                "I could not find an order linked to your account or message. "
                                "Could you please share your order number so I can assist you?"
                            ),
                        },
                    )
                ],
            )

        order = order_results[-1].get("order") or {}
        order_number = order.get("order_number", "UNKNOWN")
        order_total = Decimal(str(order.get("total_amount", "0.00")))

        # Fraud-flagged orders MUST always be escalated
        if order.get("fraud_flag"):
            if "escalate_to_human" not in tool_results:
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_fraud_esc_{self.call_count}",
                            name="escalate_to_human",
                            arguments={
                                "ticket_id": ticket_id,
                                "escalation_reason": f"Order {order_number} is flagged for potential fraud review.",
                                "priority": "URGENT",
                            },
                        )
                    ],
                )
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_fraud_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": (
                                f"Your inquiry regarding order {order_number} requires specialist review. "
                                "I have escalated this ticket to our security and support team, who will follow up shortly."
                            ),
                        },
                    )
                ],
            )

        # Intent: Refund
        body_text = ctx["customer_body_only"]
        if "refund" in text_lower or "money back" in text_lower:
            if "issue_refund" not in tool_results:
                amt = order_total
                m_amt = _AMOUNT_RE.search(body_text)
                if m_amt:
                    try:
                        parsed = Decimal(m_amt.group(1)).quantize(Decimal("0.01"))
                        if parsed > Decimal("0.00"):
                            amt = parsed
                    except InvalidOperation:
                        pass
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_refund_{self.call_count}",
                            name="issue_refund",
                            arguments={
                                "order_id": order_number,
                                "amount": str(amt),
                                "reason": "Customer requested refund via support ticket.",
                                "idempotency_key": f"refund:{ticket_id}:{order_number}",
                            },
                        )
                    ],
                )
            ref_res = tool_results["issue_refund"][-1]
            status = ref_res.get("status")
            if status == "COMPLETED" or status == "IDEMPOTENT_REPLAY":
                ref_amt = (ref_res.get("refund") or {}).get("amount", str(order_total))
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_ref_ok_{self.call_count}",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": (
                                    f"Your refund of ${ref_amt} for order {order_number} has been processed "
                                    "and confirmed. Please allow 3-5 business days for it to reflect on your statement."
                                ),
                            },
                        )
                    ],
                )
            if status == "ESCALATE_FRAUD" or ref_res.get("requires_escalation"):
                if "escalate_to_human" not in tool_results:
                    return self._resp(
                        messages,
                        tool_calls=[
                            ToolCallRequest(
                                id=f"fake_ref_esc_{self.call_count}",
                                name="escalate_to_human",
                                arguments={
                                    "ticket_id": ticket_id,
                                    "escalation_reason": ref_res.get("message", "Refund requires manual escalation."),
                                    "priority": "HIGH",
                                },
                            )
                        ],
                    )
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_ref_rej_{self.call_count}",
                        name="reply_to_customer",
                        arguments={
                            "ticket_id": ticket_id,
                            "response_message": f"I was unable to complete your refund for order {order_number}: {ref_res.get('message', 'Policy restriction.')}",
                        },
                    )
                ],
            )

        # Intent: Replacement
        if "replace" in text_lower or "damaged" in text_lower or "broken" in text_lower:
            if "send_replacement" not in tool_results:
                return self._resp(
                    messages,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"fake_rep_{self.call_count}",
                            name="send_replacement",
                            arguments={
                                "order_id": order_number,
                                "reason": "Customer requested replacement for order issue.",
                                "items": [],
                            },
                        )
                    ],
                )
            rep_res = tool_results["send_replacement"][-1]
            if rep_res.get("ok"):
                rep_id = (rep_res.get("replacement") or {}).get("id", "")
                msg = (
                    f"I have submitted a replacement request ({rep_id}) for order {order_number}. "
                    "You will receive tracking details once it ships."
                )
            else:
                msg = f"I could not submit a replacement for order {order_number}: {rep_res.get('message', 'Order ineligible.')}"
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_rep_reply_{self.call_count}",
                        name="reply_to_customer",
                        arguments={"ticket_id": ticket_id, "response_message": msg},
                    )
                ],
            )

        # Intent: Shipping / tracking / order status
        if "track_shipment" not in tool_results:
            return self._resp(
                messages,
                tool_calls=[
                    ToolCallRequest(
                        id=f"fake_track_{self.call_count}",
                        name="track_shipment",
                        arguments={"order_id": order_number},
                    )
                ],
            )
        shipments = tool_results["track_shipment"][-1].get("shipments") or []
        if shipments:
            lines = [
                f"- {s['carrier']} ({s['tracking_number']}): {s['shipment_status']}"
                + (f", est. delivery {s['estimated_delivery'][:10]}" if s.get("estimated_delivery") else "")
                + (f", delivered {s['actual_delivery'][:10]}" if s.get("actual_delivery") else "")
                for s in shipments
            ]
            ship_summary = "\n".join(lines)
            msg = (
                f"Here is the latest update for order {order_number} "
                f"(status: {order.get('order_status')}, total: ${order.get('total_amount')}):\n{ship_summary}"
            )
        else:
            msg = (
                f"Order {order_number} currently has status {order.get('order_status')} "
                f"(total: ${order.get('total_amount')}) with no shipment tracking assigned yet."
            )
        return self._resp(
            messages,
            tool_calls=[
                ToolCallRequest(
                    id=f"fake_status_reply_{self.call_count}",
                    name="reply_to_customer",
                    arguments={"ticket_id": ticket_id, "response_message": msg},
                )
            ],
        )
