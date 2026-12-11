"""Anthropic Messages API streaming backend."""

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


class AnthropicBackend:
    name = "anthropic"

    def __init__(
        self,
        *,
        model: str = "claude-3-5-haiku-latest",
        api_key: str | None = None,
        base_url: str = "https://api.anthropic.com/v1",
        timeout_s: float = 2.5,
        client: httpx.AsyncClient | None = None,
    ):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._client = client

    def _convert(self, messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for message in messages:
            role = message["role"]
            if role == "system":
                system_parts.append(str(message.get("content") or ""))
                continue
            if role == "tool":
                converted.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": message.get("tool_call_id", ""),
                                "content": str(message.get("content") or ""),
                            }
                        ],
                    }
                )
                continue
            if role == "assistant" and message.get("tool_calls"):
                blocks: list[dict[str, Any]] = []
                if message.get("content"):
                    blocks.append({"type": "text", "text": message["content"]})
                for call in message["tool_calls"]:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": call["id"],
                            "name": call["function"]["name"],
                            "input": parse_tool_arguments(call["function"].get("arguments")),
                        }
                    )
                converted.append({"role": "assistant", "content": blocks})
                continue
            converted.append({"role": role, "content": str(message.get("content") or "")})
        return "\n\n".join(system_parts), converted

    async def astream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, ctx: Any = None
    ) -> AsyncIterator[Delta]:
        system, converted = self._convert(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 400,
            "messages": converted,
            "stream": True,
            "temperature": 0.2,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {
                    "name": spec["function"]["name"],
                    "description": spec["function"].get("description", ""),
                    "input_schema": spec["function"]["parameters"],
                }
                for spec in tools
            ]

        headers = {
            "content-type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key

        client = self._client or httpx.AsyncClient(timeout=self.timeout_s)
        current_name = ""
        current_id = ""
        current_json = ""
        try:
            async with client.stream(
                "POST",
                f"{self.base_url}/messages",
                json=payload,
                headers=headers,
                timeout=self.timeout_s,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode(errors="replace")[:400]
                    raise LLMBadResponse(f"provider status {response.status_code}: {body}")
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    try:
                        event = json.loads(data)
                    except ValueError:
                        continue
                    etype = event.get("type")
                    if etype == "content_block_start":
                        block = event.get("content_block") or {}
                        if block.get("type") == "tool_use":
                            current_name = block.get("name", "")
                            current_id = block.get("id", "call")
                            current_json = ""
                    elif etype == "content_block_delta":
                        delta = event.get("delta") or {}
                        if delta.get("type") == "text_delta":
                            yield TextDelta(delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta":
                            current_json += delta.get("partial_json", "")
                    elif etype == "content_block_stop":
                        if current_name:
                            yield ToolCallRequest(
                                name=current_name,
                                arguments=parse_tool_arguments(current_json or "{}"),
                                id=current_id or "call",
                            )
                            current_name = ""
            yield StreamDone()
        except httpx.TimeoutException as exc:
            raise LLMTimeout(f"anthropic timed out after {self.timeout_s}s") from exc
        finally:
            if self._client is None:
                await client.aclose()
