from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal


class LLMError(Exception):
    """Base error for LLM provider failures."""

    retryable: bool = False

    def __init__(self, message: str, *, error_code: str = "LLM_ERROR", retryable: bool | None = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        if retryable is not None:
            self.retryable = retryable


class LLMRateLimitError(LLMError):
    retryable = True

    def __init__(self, message: str = "LLM provider rate limit exceeded"):
        super().__init__(message, error_code="RATE_LIMIT", retryable=True)


class LLMTimeoutError(LLMError):
    retryable = True

    def __init__(self, message: str = "LLM provider request timed out"):
        super().__init__(message, error_code="TIMEOUT", retryable=True)


class LLMTransientError(LLMError):
    retryable = True

    def __init__(self, message: str = "Transient LLM provider failure"):
        super().__init__(message, error_code="TRANSIENT_ERROR", retryable=True)


class LLMMalformedResponseError(LLMError):
    retryable = True

    def __init__(self, message: str = "LLM returned malformed output"):
        super().__init__(message, error_code="MALFORMED_RESPONSE", retryable=True)


class LLMConfigurationError(LLMError):
    retryable = False

    def __init__(self, message: str = "LLM provider is misconfigured"):
        super().__init__(message, error_code="CONFIG_ERROR", retryable=False)


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any] | Any
    thought_signature: str | None = None


@dataclass
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "tool_calls": [
                {
                    "id": tc.id,
                    "name": tc.name,
                    "arguments": tc.arguments,
                    **({"thought_signature": tc.thought_signature} if tc.thought_signature else {}),
                }
                for tc in self.tool_calls
            ],
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LLMMessage":
        tcs = [
            ToolCallRequest(
                id=str(tc.get("id", "")),
                name=str(tc.get("name", "")),
                arguments=tc.get("arguments", {}),
                thought_signature=tc.get("thought_signature"),
            )
            for tc in data.get("tool_calls", [])
        ]
        return cls(
            role=data["role"],
            content=str(data.get("content", "")),
            tool_calls=tcs,
            tool_call_id=data.get("tool_call_id"),
            tool_name=data.get("tool_name"),
        )


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost: Decimal = Decimal("0.000000")
    raw_stop_reason: str | None = None


class LLMProvider(ABC):
    """Provider-agnostic interface supporting native structured tool calling."""

    provider_name: str = "base"
    model_name: str = "unknown"

    @abstractmethod
    def generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        """Send messages and tool definitions to the model and return a structured response."""
