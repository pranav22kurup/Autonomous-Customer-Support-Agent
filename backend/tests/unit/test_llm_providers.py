import json
from unittest.mock import patch

import httpx
import pytest

from app.agents.llm.base import (
    LLMConfigurationError,
    LLMMessage,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.agents.llm.factory import create_llm_provider
from app.agents.llm.gemini import GeminiProvider
from app.agents.llm.groq import GroqProvider
from app.agents.llm.ollama import OllamaProvider
from app.tools.registry import get_tool_schemas


def test_factory_returns_expected_provider():
    p = create_llm_provider(provider="fake")
    assert p.provider_name == "fake"
    with pytest.raises(LLMConfigurationError):
        create_llm_provider(provider="unknown_xyz")


def test_gemini_provider_parses_function_call_and_429():
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal thought", "thought": True},
                                {
                                    "functionCall": {"name": "get_order", "args": {"order_number": "ORD-10001"}},
                                    "thoughtSignature": "sig-abc-123",
                                },
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 12, "totalTokenCount": 62},
            },
        )

    captured_body = {}

    def _echo_check_handler(request: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Done"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 60, "candidatesTokenCount": 5, "totalTokenCount": 65},
            },
        )

    provider = GeminiProvider(api_key="test-key", model_name="gemini-3.5-flash-lite")
    real_client = httpx.Client
    with patch("app.agents.llm.gemini.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_ok_handler))):
        resp = provider.generate([LLMMessage(role="user", content="check ORD-10001")], get_tool_schemas())
    assert len(resp.tool_calls) == 1
    assert resp.content == ""  # thought=True text skipped
    assert resp.tool_calls[0].name == "get_order"
    assert resp.tool_calls[0].thought_signature == "sig-abc-123"
    assert resp.total_tokens == 62

    # Ensure thoughtSignature persists through LLMMessage serialization and echoes back to Gemini
    roundtripped = LLMMessage.from_dict(
        LLMMessage(role="assistant", tool_calls=resp.tool_calls).to_dict()
    )
    with patch("app.agents.llm.gemini.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_echo_check_handler))):
        provider.generate([LLMMessage(role="user", content="hi"), roundtripped], get_tool_schemas())
    model_parts = captured_body["contents"][1]["parts"]
    assert model_parts[0]["thoughtSignature"] == "sig-abc-123"

    def _429_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="quota exceeded")

    with patch("app.agents.llm.gemini.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_429_handler))):
        with pytest.raises(LLMRateLimitError):
            provider.generate([LLMMessage(role="user", content="hi")], [])


def test_groq_provider_parses_tool_calls_and_timeout():
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "track_shipment",
                                        "arguments": json.dumps({"order_id": "ORD-10002"}),
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50},
            },
        )

    provider = GroqProvider(api_key="test-groq-key")
    real_client = httpx.Client
    with patch("app.agents.llm.groq.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_ok_handler))):
        resp = provider.generate([LLMMessage(role="user", content="track")], get_tool_schemas())
    assert resp.tool_calls[0].name == "track_shipment"
    assert resp.tool_calls[0].arguments == {"order_id": "ORD-10002"}

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with patch("app.agents.llm.groq.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_timeout_handler))):
        with pytest.raises(LLMTimeoutError):
            provider.generate([LLMMessage(role="user", content="track")], [])


def test_ollama_provider_parses_tool_calls():
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": "Checking customer",
                    "tool_calls": [{"function": {"name": "lookup_customer", "arguments": {}}}],
                },
                "prompt_eval_count": 30,
                "eval_count": 8,
            },
        )

    provider = OllamaProvider()
    real_client = httpx.Client
    with patch("app.agents.llm.ollama.httpx.Client", lambda **kw: real_client(transport=httpx.MockTransport(_ok_handler))):
        resp = provider.generate([LLMMessage(role="user", content="hi")], get_tool_schemas())
    assert resp.tool_calls[0].name == "lookup_customer"
    assert resp.total_tokens == 38
