"""The agent loop: prompt -> LLM/policy -> tools -> speech tokens.

The orchestrator is transport-agnostic. It yields events that the call session
turns into Conversation Relay WebSocket messages, which keeps the audio layer
and the reasoning layer independently testable.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Union

from .agent.guardrails import (
    EMERGENCY_SCRIPT,
    SentenceChunker,
    detect_emergency,
    sanitize_claims,
)
from .agent.persona import SYSTEM_PROMPT, build_context_note
from .config import Settings
from .llm.base import (
    StreamDone,
    TextDelta,
    ToolCallRequest,
    assistant_tool_message,
    tool_result_message,
)
from .store import Store
from .tools.registry import Toolbox

log = logging.getLogger(__name__)


@dataclass
class TokenEvent:
    text: str


@dataclass
class ToolEvent:
    name: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class NoticeEvent:
    kind: str
    detail: str = ""


@dataclass
class EndEvent:
    handoff: dict[str, Any]


Event = Union[TokenEvent, ToolEvent, NoticeEvent, EndEvent]


class AgentOrchestrator:
    def __init__(
        self,
        settings: Settings,
        backend: Any,
        fallback: Any,
        toolbox: Toolbox,
        store: Store,
    ):
        self.settings = settings
        self.backend = backend
        self.fallback = fallback
        self.toolbox = toolbox
        self.store = store

    # -- main entry ------------------------------------------------------
    async def respond(self, session: Any, user_text: str) -> AsyncIterator[Event]:
        session.history.append({"role": "user", "content": user_text})
        self.store.add_turn(session.session_id, "user", user_text)

        emergency = detect_emergency(user_text)
        if emergency.is_emergency:
            async for event in self._emergency(session, emergency.trigger or "emergency"):
                yield event
            return

        produced_text = False
        for round_index in range(max(1, self.settings.llm_max_rounds)):
            calls: list[ToolCallRequest] = []
            text_parts: list[str] = []
            chunker = SentenceChunker()
            started = time.perf_counter()
            first_token_at: float | None = None
            try:
                async with asyncio.timeout(self.settings.llm_timeout_s * 2):
                    async for delta in self.backend.astream(
                        session.messages(), self.toolbox.specs, ctx=session
                    ):
                        if isinstance(delta, TextDelta):
                            if first_token_at is None:
                                first_token_at = time.perf_counter()
                            text_parts.append(delta.text)
                            for sentence in chunker.push(delta.text):
                                safe, hits = sanitize_claims(sentence)
                                if hits:
                                    self.store.record_metric(
                                        session.session_id, "guardrail.claim_blocked", len(hits)
                                    )
                                if safe:
                                    produced_text = True
                                    yield TokenEvent(safe)
                        elif isinstance(delta, ToolCallRequest):
                            calls.append(delta)
                        elif isinstance(delta, StreamDone):
                            continue
            except Exception as exc:  # provider timeout, transport, or bad payload
                log.warning("LLM round failed (%s); falling back to policy", exc)
                self.store.record_metric(session.session_id, "llm.failover", 1)
                yield NoticeEvent("llm_failover", str(exc))
                async for event in self._fallback(session, user_text, chunker):
                    if isinstance(event, TokenEvent):
                        produced_text = True
                    yield event
                calls = []
                break

            if first_token_at:
                self.store.record_metric(
                    session.session_id,
                    "llm.first_token_ms",
                    (first_token_at - started) * 1000,
                )
            self.store.record_metric(
                session.session_id, "llm.round_ms", (time.perf_counter() - started) * 1000
            )

            remainder = chunker.flush()
            if remainder:
                safe, hits = sanitize_claims(remainder)
                if hits:
                    self.store.record_metric(session.session_id, "guardrail.claim_blocked", len(hits))
                if safe:
                    produced_text = True
                    yield TokenEvent(safe)

            reply_text = "".join(text_parts).strip()
            if calls:
                session.history.append(assistant_tool_message(calls, text=reply_text))
                for call in calls:
                    result = await self.toolbox.call(call.name, call.arguments, session)
                    session.history.append(
                        tool_result_message(call.id, call.name, result.to_json())
                    )
                    session.tool_log.append(
                        {"name": call.name, "ok": result.ok, "args": call.arguments}
                    )
                    self.store.record_metric(session.session_id, f"tool.{call.name}", 1)
                    yield ToolEvent(call.name, result.ok, result.data)
                continue

            session.history.append({"role": "assistant", "content": reply_text})
            break
        else:
            yield NoticeEvent("max_rounds")

        if not produced_text:
            async for event in self._fallback(session, user_text, None):
                yield event

        if getattr(session, "ready_to_end", False) or getattr(session, "escalated", False):
            yield EndEvent(self.handoff(session))

    # -- helpers ---------------------------------------------------------
    async def _fallback(
        self, session: Any, user_text: str, chunker: SentenceChunker | None
    ) -> AsyncIterator[Event]:
        try:
            async for delta in self.fallback.astream(
                session.messages(), self.toolbox.specs, ctx=session
            ):
                if isinstance(delta, TextDelta):
                    safe, _ = sanitize_claims(delta.text)
                    if safe:
                        yield TokenEvent(safe)
                elif isinstance(delta, ToolCallRequest):
                    result = await self.toolbox.call(delta.name, delta.arguments, session)
                    session.history.append(assistant_tool_message([delta]))
                    session.history.append(
                        tool_result_message(delta.id, delta.name, result.to_json())
                    )
                    session.tool_log.append(
                        {"name": delta.name, "ok": result.ok, "args": delta.arguments}
                    )
                    yield ToolEvent(delta.name, result.ok, result.data)
        except Exception as exc:  # last resort: never leave the caller in silence
            log.exception("fallback failed: %s", exc)
            yield NoticeEvent("fallback_failed", str(exc))
            yield TokenEvent("I'm having trouble reaching the briefing service. I'm paging the duty mechanic for you.")

    async def _emergency(self, session: Any, trigger: str) -> AsyncIterator[Event]:
        session.emergency = True
        session.blocked_reason = trigger
        self.store.record_metric(session.session_id, "guardrail.emergency", 1)
        for piece in _split_sentences(EMERGENCY_SCRIPT):
            yield TokenEvent(piece)
        result = await self.toolbox.call(
            "escalate_to_duty", {"reason": "emergency", "detail": trigger}, session
        )
        session.tool_log.append({"name": "escalate_to_duty", "ok": result.ok})
        await self.toolbox.call(
            "send_ops_sms",
            {"message": f"EMERGENCY call {session.tail or 'unknown tail'}: {trigger}. Caller on the line."},
            session,
        )
        for piece in _split_sentences(
            "I've paged the duty mechanic and flagged this call. Stay on the line."
        ):
            yield TokenEvent(piece)
        yield EndEvent(
            {
                "reason": "emergency",
                "transfer": True,
                "trigger": trigger,
                "tail": session.tail,
                "closing": "Connecting you to the duty mechanic.",
            }
        )

    def handoff(self, session: Any) -> dict[str, Any]:
        reason = getattr(session, "escalation_reason", None) or (
            "critical_discrepancy" if getattr(session, "grounded", False) else "checklist_complete"
        )
        checklist = getattr(session, "checklist", None)
        blocked = bool(
            getattr(session, "blocked_reason", None) or (checklist is not None and checklist.blocked)
        )
        return {
            "reason": reason,
            "transfer": bool(getattr(session, "escalated", False)),
            "tail": session.tail,
            "discrepancies": list(getattr(session, "discrepancy_ids", [])),
            "blocked": blocked,
            "closing": "Log entry saved as a draft for the duty mechanic. Fly safe.",
        }

    def system_message(self, session: Any) -> dict[str, Any]:
        note = build_context_note(session)
        return {"role": "system", "content": SYSTEM_PROMPT + ("\n\n" + note if note else "")}


def _split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in text.replace("  ", " ").split(". ") if p.strip()]
    return [p if p.endswith((".", "?", "!")) else p + "." for p in parts]
