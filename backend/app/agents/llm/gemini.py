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


def _strip_unsupported_schema_keys(schema: Any) -> Any:
    """Gemini function declarations reject certain JSON Schema keys like additionalProperties/title/$defs."""
    if isinstance(schema, list):
        return [_strip_unsupported_schema_keys(item) for item in schema]
    if not isinstance(schema, dict):
        return schema

    defs = schema.get("$defs", {})

    def _clean(node: Any) -> Any:
        if isinstance(node, list):
            return [_clean(i) for i in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node and isinstance(node["$ref"], str):
            ref_name = node["$ref"].split("/")[-1]
            if ref_name in defs:
                return _clean(defs[ref_name])
        cleaned: dict[str, Any] = {}
        for k, v in node.items():
            if k in (
                "additionalProperties",
                "title",
                "$defs",
                "default",
                "exclusiveMinimum",
                "exclusiveMaximum",
                "minLength",
                "maxLength",
                "pattern",
            ):
                continue
            if k == "anyOf" and isinstance(v, list):
                non_null = [item for item in v if item.get("type") != "null"]
                if non_null:
                    cleaned.update(_clean(non_null[0]))
                continue
            cleaned[k] = _clean(v)
        # Convert numeric string patterns or Pydantic Decimal schemas to number for Gemini
        if "type" not in cleaned and "properties" in cleaned:
            cleaned["type"] = "object"
        return cleaned

    return _clean(schema)


class GeminiProvider(LLMProvider):
    """Google Gemini REST API provider with native function calling (free-tier compatible)."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
    ):
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    def generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                system_texts.append(msg.content)
            elif msg.role == "user":
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
            elif msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    fc_part: dict[str, Any] = {
                        "functionCall": {
                            "name": tc.name,
                            "args": tc.arguments if isinstance(tc.arguments, dict) else {},
                        }
                    }
                    if tc.thought_signature:
                        fc_part["thoughtSignature"] = tc.thought_signature
                    parts.append(fc_part)
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif msg.role == "tool":
                import json

                try:
                    parsed = json.loads(msg.content)
                except Exception:
                    parsed = {"result": msg.content}
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": msg.tool_name or "tool",
                                    "response": {"result": parsed},
                                }
                            }
                        ],
                    }
                )

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.1},
        }
        if system_texts:
            body["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t["name"],
                            "description": t["description"],
                            "parameters": _strip_unsupported_schema_keys(t["parameters"]),
                        }
                        for t in tools
                    ]
                }
            ]

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(url, params={"key": self.api_key}, json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Gemini request timed out after {self.timeout_seconds}s") from exc
        except httpx.RequestError as exc:
            raise LLMTransientError(f"Gemini network error: {exc}") from exc

        if resp.status_code == 429:
            raise LLMRateLimitError(f"Gemini rate limit exceeded (429): {resp.text[:300]}")
        if resp.status_code >= 500:
            raise LLMTransientError(f"Gemini server error ({resp.status_code}): {resp.text[:300]}")
        if resp.status_code >= 400:
            raise LLMConfigurationError(f"Gemini client error ({resp.status_code}): {resp.text[:300]}")

        try:
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise LLMMalformedResponseError("Gemini returned empty candidates list")
            parts = candidates[0].get("content", {}).get("parts", [])
        except LLMMalformedResponseError:
            raise
        except Exception as exc:
            raise LLMMalformedResponseError(f"Malformed Gemini JSON response: {exc}") from exc

        text_chunks: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for idx, part in enumerate(parts):
            if part.get("thought"):
                continue
            if "text" in part and part["text"]:
                text_chunks.append(str(part["text"]))
            if "functionCall" in part:
                fc = part["functionCall"]
                sig = part.get("thoughtSignature") or part.get("thought_signature")
                tool_calls.append(
                    ToolCallRequest(
                        id=f"gemini_tc_{idx}_{fc.get('name', 'tool')}",
                        name=str(fc.get("name", "")),
                        arguments=fc.get("args", {}),
                        thought_signature=str(sig) if sig else None,
                    )
                )

        usage = data.get("usageMetadata", {})
        prompt_tokens = int(usage.get("promptTokenCount", 0))
        completion_tokens = int(usage.get("candidatesTokenCount", 0))
        total_tokens = int(usage.get("totalTokenCount", prompt_tokens + completion_tokens))

        return LLMResponse(
            content="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            raw_stop_reason=candidates[0].get("finishReason"),
        )
