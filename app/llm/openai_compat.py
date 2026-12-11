"""OpenAI-compatible streaming backend (OpenAI, Gemini compat, vLLM, ...)."""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from .base import (
    Delta,
    LLMBadResponse,
    LLMTimeout,
    StreamDone,
    TextDelta,
    ToolCallRequest,
    parse_tool_arguments,
)


class OpenAICompatibleBackend:
    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        base_url: str = "https://api.openai.com/v1",
        timeout_s: float = 2.5,
        client: httpx.AsyncClient | None = None,
        provider_name: str = "openai",
    ):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._client = client
        self.name = provider_name

    async def astream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, ctx: Any = None
    ) -> AsyncIterator[Delta]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_clean(m) for m in messages],
            "stream": True,
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        client = self._client or httpx.AsyncClient(timeout=self.timeout_s)
        calls: dict[int, dict[str, Any]] = {}
        try:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=self.timeout_s,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode(errors="replace")[:400]
                    raise LLMBadResponse(f"provider status {response.status_code}: {body}")
                async for line in response.aiter_lines():
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    for choice in chunk.get("choices", []):
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            yield TextDelta(delta["content"])
                        for call in delta.get("tool_calls") or []:
                            slot = calls.setdefault(
                                call.get("index", 0),
                                {"id": None, "name": "", "arguments": ""},
                            )
                            if call.get("id"):
                                slot["id"] = call["id"]
                            fn = call.get("function") or {}
                            if fn.get("name"):
                                slot["name"] += fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
            for index, slot in sorted(calls.items()):
                if not slot["name"]:
                    continue
                yield ToolCallRequest(
                    name=slot["name"],
                    arguments=parse_tool_arguments(slot["arguments"]),
                    id=slot["id"] or f"call_{index}",
                )
            yield StreamDone()
        except httpx.TimeoutException as exc:
            raise LLMTimeout(f"{self.name} timed out after {self.timeout_s}s") from exc
        finally:
            if self._client is None:
                await client.aclose()


def _clean(message: dict[str, Any]) -> dict[str, Any]:
    allowed = {k: v for k, v in message.items() if k in {"role", "content", "name", "tool_calls", "tool_call_id"}}
    if allowed.get("content") is None and not allowed.get("tool_calls"):
        allowed["content"] = ""
    return allowed
