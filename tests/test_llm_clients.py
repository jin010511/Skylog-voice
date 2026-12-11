from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.llm.anthropic_backend import AnthropicBackend
from app.llm.base import LLMBadResponse, LLMTimeout, TextDelta, ToolCallRequest
from app.llm.factory import build_backend
from app.llm.openai_compat import OpenAICompatibleBackend
from app.llm.policy import PolicyBackend


def collect(backend):
    async def run():
        return [d async for d in backend.astream([{"role": "user", "content": "hi"}], [])]

    return asyncio.run(run())


def openai_backend(handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleBackend(
        model="gpt-test", api_key="sk-test", client=client, timeout_s=2.0
    )


def test_openai_streams_text():
    def handler(request):
        body = (
            'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"there."}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    deltas = collect(openai_backend(handler))
    text = "".join(d.text for d in deltas if isinstance(d, TextDelta))
    assert text == "Hello there."


def test_openai_assembles_tool_calls():
    def handler(request):
        body = (
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1",'
            '"function":{"name":"lookup_aircraft","arguments":"{\\"tail\\":"}}]}}]}\n\n'
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,'
            '"function":{"arguments":"\\"N123AB\\"}"}}]}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    deltas = collect(openai_backend(handler))
    calls = [d for d in deltas if isinstance(d, ToolCallRequest)]
    assert calls[0].name == "lookup_aircraft"
    assert calls[0].arguments == {"tail": "N123AB"}
    assert calls[0].id == "call_1"


def test_openai_sends_auth_and_model():
    captured = {}

    def handler(request):
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, content=b"data: [DONE]\n\n")

    collect(openai_backend(handler))
    assert captured["auth"] == "Bearer sk-test"
    assert captured["payload"]["model"] == "gpt-test"
    assert captured["payload"]["stream"] is True


def test_openai_timeout_raises():
    def handler(request):
        raise httpx.ReadTimeout("slow provider", request=request)

    with pytest.raises(LLMTimeout):
        collect(openai_backend(handler))


def test_openai_bad_status_raises():
    def handler(request):
        return httpx.Response(500, content=b"boom")

    with pytest.raises(LLMBadResponse):
        collect(openai_backend(handler))


def anthropic_backend(handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AnthropicBackend(api_key="sk-ant", client=client, timeout_s=2.0)


def test_anthropic_text_and_tools():
    events = [
        {"type": "content_block_start", "content_block": {"type": "text"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Checking. "}},
        {"type": "content_block_stop"},
        {
            "type": "content_block_start",
            "content_block": {"type": "tool_use", "id": "toolu_1", "name": "lookup_mel"},
        },
        {
            "type": "content_block_delta",
            "delta": {"type": "input_json_delta", "partial_json": '{"query": "landing light"}'},
        },
        {"type": "content_block_stop"},
    ]
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events)

    def handler(request):
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    deltas = collect(anthropic_backend(handler))
    assert "".join(d.text for d in deltas if isinstance(d, TextDelta)) == "Checking. "
    call = next(d for d in deltas if isinstance(d, ToolCallRequest))
    assert call.name == "lookup_mel"
    assert call.arguments == {"query": "landing light"}


def test_factory_defaults_to_policy():
    settings = Settings(store_path=":memory:")
    assert isinstance(build_backend(settings), PolicyBackend)


def test_factory_uses_openai_with_key():
    settings = Settings(llm_mode="openai", llm_api_key="sk-test", store_path=":memory:")
    backend = build_backend(settings)
    assert isinstance(backend, OpenAICompatibleBackend)
    assert backend.name == "openai"


def test_factory_falls_back_without_key():
    settings = Settings(llm_mode="openai", llm_api_key=None, store_path=":memory:")
    assert isinstance(build_backend(settings), PolicyBackend)


def test_factory_gemini_uses_compat_endpoint():
    settings = Settings(llm_mode="gemini", llm_api_key="g-key", store_path=":memory:")
    backend = build_backend(settings)
    assert "generativelanguage" in backend.base_url
