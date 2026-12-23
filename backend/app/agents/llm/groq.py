import json
from typing import Any

import httpx

from app.agents.llm.base import (
    LLMConfigurationError,
    LLMMalformedResponseError,
    LLMMessage,
    LLMProvider,
    LLMRateLimitError,
    LLMResponse,
    LLMTimeoutError,
    LLMTransientError,
    ToolCallRequest,
)


class GroqProvider(LLMProvider):
    """Groq OpenAI-compatible API provider with native tool calling (free-tier compatible)."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "openai/gpt-oss-120b",
        timeout_seconds: float = 30.0,
        base_url: str = "https://api.groq.com/openai/v1",
    ):
        if not api_key:
            raise LLMConfigurationError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")

    def generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        formatted_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role in ("system", "user"):
                formatted_messages.append({"role": msg.role, "content": msg.content})
            elif msg.role == "assistant":
                entry: dict[str, Any] = {"role": "assistant", "content": msg.content or None}
                if msg.tool_calls:
                    entry["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments)
                                if isinstance(tc.arguments, dict)
                                else str(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                formatted_messages.append(entry)
            elif msg.role == "tool":
                formatted_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.tool_call_id or "tool_call",
                        "name": msg.tool_name or "tool",
                        "content": msg.content,
                    }
                )

        body: dict[str, Any] = {
            "model": self.model_name,
            "messages": formatted_messages,
            "temperature": 0.1,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Groq request timed out after {self.timeout_seconds}s") from exc
        except httpx.RequestError as exc:
            raise LLMTransientError(f"Groq network error: {exc}") from exc

        if resp.status_code == 429:
            raise LLMRateLimitError(f"Groq rate limit exceeded (429): {resp.text[:300]}")
        if resp.status_code >= 500:
            raise LLMTransientError(f"Groq server error ({resp.status_code}): {resp.text[:300]}")
        if resp.status_code >= 400:
            raise LLMConfigurationError(f"Groq client error ({resp.status_code}): {resp.text[:300]}")

        try:
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise LLMMalformedResponseError("Groq returned empty choices list")
            choice = choices[0]
            message = choice.get("message", {})
        except LLMMalformedResponseError:
            raise
        except Exception as exc:
            raise LLMMalformedResponseError(f"Malformed Groq JSON response: {exc}") from exc

        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", "{}")
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = raw_args  # Handled cleanly as malformed tool args by ToolExecutor
            tool_calls.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"groq_tc_{idx}"),
                    name=str(fn.get("name", "")),
                    arguments=parsed_args,
                )
            )

        usage = data.get("usage", {})
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens))

        return LLMResponse(
            content=str(message.get("content") or "").strip(),
            tool_calls=tool_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            raw_stop_reason=choice.get("finish_reason"),
        )
