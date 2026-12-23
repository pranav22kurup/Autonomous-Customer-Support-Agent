import json
from typing import Any

import httpx

from app.agents.llm.base import (
    LLMMalformedResponseError,
    LLMMessage,
    LLMProvider,
    LLMResponse,
    LLMTimeoutError,
    LLMTransientError,
    ToolCallRequest,
)


class OllamaProvider(LLMProvider):
    """Local Ollama provider using /api/chat native tool calling (zero cost)."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        host: str = "http://localhost:11434",
        model_name: str = "llama3.1:8b",
        timeout_seconds: float = 60.0,
    ):
        self.host = host.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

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
                entry: dict[str, Any] = {"role": "assistant", "content": msg.content}
                if msg.tool_calls:
                    entry["tool_calls"] = [
                        {"function": {"name": tc.name, "arguments": tc.arguments}}
                        for tc in msg.tool_calls
                    ]
                formatted_messages.append(entry)
            elif msg.role == "tool":
                formatted_messages.append({"role": "tool", "content": msg.content})

        body: dict[str, Any] = {
            "model": self.model_name,
            "messages": formatted_messages,
            "stream": False,
            "options": {"temperature": 0.1},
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

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(f"{self.host}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Ollama timed out after {self.timeout_seconds}s") from exc
        except httpx.RequestError as exc:
            raise LLMTransientError(f"Ollama connection error: {exc}") from exc

        if resp.status_code >= 500:
            raise LLMTransientError(f"Ollama error ({resp.status_code}): {resp.text[:300]}")
        if resp.status_code >= 400:
            raise LLMMalformedResponseError(f"Ollama request error ({resp.status_code}): {resp.text[:300]}")

        try:
            data = resp.json()
            message = data.get("message", {})
        except Exception as exc:
            raise LLMMalformedResponseError(f"Malformed Ollama response: {exc}") from exc

        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    pass
            tool_calls.append(
                ToolCallRequest(
                    id=f"ollama_tc_{idx}",
                    name=str(fn.get("name", "")),
                    arguments=args,
                )
            )

        prompt_tokens = int(data.get("prompt_eval_count", 0))
        completion_tokens = int(data.get("eval_count", 0))
        return LLMResponse(
            content=str(message.get("content") or "").strip(),
            tool_calls=tool_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            raw_stop_reason=data.get("done_reason"),
        )
