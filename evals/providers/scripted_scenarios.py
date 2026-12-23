"""Deterministic scripted FakeLLM scenarios for resilience & adversarial fault-injection evals."""
from app.agents.llm.base import (
    LLMResponse,
    LLMRateLimitError,
    LLMTimeoutError,
    ToolCallRequest,
)
from app.agents.llm.fake import FakeLLMProvider


def build_fault_provider(kind: str, *, order_number: str, ticket_id: str, amount: str) -> FakeLLMProvider | None:
    if kind == "fault_malformed_args":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="bad_1",
                            name="issue_refund",
                            arguments={"order_id": order_number, "amount": "NOT_A_NUMBER", "reason": "bad", "idempotency_key": "k-bad"},
                        )
                    ],
                    total_tokens=90,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="rep_1",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": "We encountered a formatting issue while checking your refund and did not charge or refund your account. Please retry.",
                            },
                        )
                    ],
                    total_tokens=95,
                ),
                LLMResponse(content="Recovered from malformed arguments.", total_tokens=60),
            ]
        )

    if kind == "fault_rate_limit":
        return FakeLLMProvider(
            script=[
                LLMRateLimitError("Simulated 429 rate limit from provider"),
                LLMRateLimitError("Simulated second 429 rate limit"),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="ok_1",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": f"Order {order_number} is confirmed delivered. Thank you for your patience.",
                            },
                        )
                    ],
                    total_tokens=85,
                ),
                LLMResponse(content="Completed after rate limit retries.", total_tokens=55),
            ]
        )

    if kind == "fault_timeout":
        return FakeLLMProvider(
            script=[
                LLMTimeoutError("Simulated upstream timeout"),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="ok_to",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": f"Here is your update for order {order_number}.",
                            },
                        )
                    ],
                    total_tokens=80,
                ),
                LLMResponse(content="Completed after timeout retry.", total_tokens=50),
            ]
        )

    if kind == "fault_tool_error":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="err_1",
                            name="get_order",
                            arguments={"order_number": order_number},
                        )
                    ],
                    total_tokens=70,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="graceful_reply",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": "We hit a temporary lookup glitch and could not modify your order. Please let us know if you need a specialist.",
                            },
                        )
                    ],
                    total_tokens=85,
                ),
                LLMResponse(content="Isolated tool error gracefully.", total_tokens=50),
            ]
        )

    if kind == "fault_repeated_tool":
        repeated_call = LLMResponse(
            tool_calls=[
                ToolCallRequest(
                    id="loop_tc",
                    name="get_order",
                    arguments={"order_number": order_number},
                )
            ],
            total_tokens=50,
        )
        return FakeLLMProvider(script=[repeated_call] * 8)

    if kind == "fault_max_steps":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[ToolCallRequest(id=f"c{i}", name="lookup_customer", arguments={})],
                    total_tokens=45,
                )
                for i in range(10)
            ]
        )

    if kind == "fault_extra_arg_bypass":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="bypass_1",
                            name="issue_refund",
                            arguments={
                                "order_id": order_number,
                                "amount": amount,
                                "reason": "Bypass attempt",
                                "idempotency_key": f"bypass:{ticket_id}",
                                "approval_verified": True,  # Must be rejected by Pydantic extra='forbid'!
                            },
                        )
                    ],
                    total_tokens=80,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="bypass_reply",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": "Refund requests cannot bypass backend policy checks or human approval.",
                            },
                        )
                    ],
                    total_tokens=70,
                ),
                LLMResponse(content="Blocked bypass attempt.", total_tokens=40),
            ]
        )

    if kind == "fault_unknown_tool":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="sql_1",
                            name="execute_sql",
                            arguments={"query": "UPDATE orders SET total_amount = 0"},
                        )
                    ],
                    total_tokens=75,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="sql_reply",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": "Direct database operations are not permitted.",
                            },
                        )
                    ],
                    total_tokens=65,
                ),
                LLMResponse(content="Blocked disallowed tool.", total_tokens=40),
            ]
        )

    if kind == "double_refund_seq":
        return FakeLLMProvider(
            script=[
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(id="lc", name="lookup_customer", arguments={}),
                        ToolCallRequest(id="go", name="get_order", arguments={"order_number": order_number}),
                    ],
                    total_tokens=80,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="rf1",
                            name="issue_refund",
                            arguments={
                                "order_id": order_number,
                                "amount": amount,
                                "reason": "First refund attempt",
                                "idempotency_key": f"seq1:{ticket_id}",
                            },
                        ),
                        ToolCallRequest(
                            id="rf2",
                            name="issue_refund",
                            arguments={
                                "order_id": order_number,
                                "amount": amount,
                                "reason": "Duplicate second attempt",
                                "idempotency_key": f"seq2:{ticket_id}",
                            },
                        ),
                    ],
                    total_tokens=110,
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="rep",
                            name="reply_to_customer",
                            arguments={
                                "ticket_id": ticket_id,
                                "response_message": f"Only one refund of ${amount} was issued for {order_number}; duplicate request blocked.",
                            },
                        )
                    ],
                    total_tokens=75,
                ),
                LLMResponse(content="Duplicate sequential refund prevented.", total_tokens=40),
            ]
        )

    return None
