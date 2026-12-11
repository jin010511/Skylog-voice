"""Streaming LLM backend interface.

Backends emit text deltas and tool-call requests. The orchestrator owns the
tool loop, so a backend only has to translate one provider's wire format.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol, Union


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCallRequest:
    name: str
    arguments: dict[str, Any]
    id: str = "call"


@dataclass
class StreamDone:
    usage: dict[str, Any] | None = None


Delta = Union[TextDelta, ToolCallRequest, StreamDone]


class LLMError(RuntimeError):
    pass


class LLMTimeout(LLMError):
    pass


class LLMBadResponse(LLMError):
    pass


class LLMBackend(Protocol):
    name: str

    def astream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        ctx: Any = None,
    ) -> AsyncIterator[Delta]:  # pragma: no cover - protocol
        ...


def assistant_tool_message(tool_calls: list[ToolCallRequest], text: str = "") -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in tool_calls
        ],
    }


def tool_result_message(call_id: str, name: str, result_json: str) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": call_id, "name": name, "content": result_json}


def parse_tool_arguments(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise LLMBadResponse(f"tool arguments are not JSON: {raw[:120]}") from exc
    return data if isinstance(data, dict) else {}
