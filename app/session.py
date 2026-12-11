"""One phone call: Conversation Relay protocol <-> agent orchestrator.

Handles setup, prompts, interruptions, DTMF, silence and the end-of-session
message. The transport is injected (`send`), so the same class runs under the
FastAPI WebSocket endpoint and inside tests without a socket.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Awaitable, Callable

from .config import Settings
from .orchestrator import (
    AgentOrchestrator,
    EndEvent,
    NoticeEvent,
    TokenEvent,
    ToolEvent,
)
from .store import Store

log = logging.getLogger(__name__)

SendFn = Callable[[dict[str, Any]], Awaitable[None]]

DTMF_MAP = {
    "1": "[dtmf] 1 confirmed, it checks out",
    "2": "[dtmf] 2 confirmed, it failed",
    "3": "repeat that",
    "9": "repeat that",
    "0": "I need the duty mechanic",
}

MAX_HISTORY = 40


def _last_question_sentence(text: str) -> str | None:
    stripped = text.strip()
    if "?" not in stripped:
        return None
    end = stripped.rfind("?")
    start = max(stripped.rfind(".", 0, end), stripped.rfind("!", 0, end)) + 1
    candidate = stripped[start:end + 1].strip()
    return candidate or None


class CallSession:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        orchestrator: AgentOrchestrator,
        send: SendFn,
        session_id: str | None = None,
    ):
        self.settings = settings
        self.store = store
        self.orchestrator = orchestrator
        self._send = send
        self.session_id = session_id or f"VX{uuid.uuid4().hex[:12].upper()}"
        self.call_sid: str | None = None
        self.caller: str | None = None
        self.direction: str = "inbound"

        # conversation / agent state
        self.history: list[dict[str, Any]] = []
        self.tail: str | None = None
        self.tail_candidate: str | None = None
        self.aircraft: dict[str, Any] | None = None
        self.checklist: Any = None
        self.awaiting_answer_for: str | None = None
        self.discrepancy_ids: list[int] = []
        self.grounded: bool = False
        self.sms_sent: int = 0
        self.escalated: bool = False
        self.escalation_reason: str | None = None
        self.emergency: bool = False
        self.blocked_reason: str | None = None
        self.ready_to_end: bool = False
        self.mel_checked: bool = False
        self.mel_ref: str | None = None
        self.mel_acknowledged: bool = False
        self.tool_log: list[dict[str, Any]] = []
        self.turn_count = 0

        self.ended = False
        self._inflight: asyncio.Task | None = None
        self._watchdog: asyncio.Task | None = None
        self._silence_count = 0
        self._last_question: str | None = None
        self._send_lock = asyncio.Lock()
        self._turn_text = ""

    # -- protocol entry --------------------------------------------------
    async def handle_raw(self, raw: str) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            self.store.record_metric(self.session_id, "ws.bad_json", 1)
            return
        if isinstance(message, dict):
            await self.handle_message(message)

    async def handle_message(self, message: dict[str, Any]) -> None:
        mtype = message.get("type")
        if mtype == "setup":
            await self.on_setup(message)
        elif mtype == "prompt":
            await self.on_prompt(message)
        elif mtype == "interrupt":
            self.on_interrupt(message)
        elif mtype == "dtmf":
            await self.on_dtmf(message)
        elif mtype == "error":
            self.store.record_metric(self.session_id, "ws.twilio_error", 1)
            self.store.add_turn(
                self.session_id, "system", "twilio error", {"description": message.get("description")}
            )
        elif mtype in {"end", "info", "tokens-played"}:
            return
        else:
            self.store.record_metric(self.session_id, "ws.unknown_type", 1)

    # -- lifecycle -------------------------------------------------------
    async def on_setup(self, message: dict[str, Any]) -> None:
        self.call_sid = message.get("callSid")
        self.caller = message.get("from")
        self.direction = message.get("direction", "inbound")
        custom = message.get("customParameters") or {}
        self.tail_candidate = custom.get("tail") or self.tail_candidate
        connection = message.get("connectionType", "initial")
        self.store.create_call(
            self.session_id, self.call_sid or "", self.tail_candidate, self.direction
        )
        self.store.add_turn(
            self.session_id,
            "system",
            "setup",
            {
                "connectionType": connection,
                "reconnectAttempt": message.get("reconnectAttempt"),
                "to": message.get("to"),
            },
        )
        if connection == "reconnect":
            self.store.record_metric(self.session_id, "ws.reconnect", 1)
            if self._last_question:
                await self._speak(self._last_question)

    async def on_prompt(self, message: dict[str, Any]) -> None:
        if not message.get("last", True):
            return
        text = str(message.get("voicePrompt") or "").strip()
        if not text:
            return
        await self._start_turn(text)

    def on_interrupt(self, message: dict[str, Any]) -> None:
        self.store.record_metric(self.session_id, "ws.interrupt", 1)
        self.store.add_turn(
            self.session_id,
            "system",
            "interrupt",
            {
                "utteranceUntilInterrupt": message.get("utteranceUntilInterrupt"),
                "durationUntilInterruptMs": message.get("durationUntilInterruptMs"),
            },
        )
        if self._inflight and not self._inflight.done():
            self._inflight.cancel()

    async def on_dtmf(self, message: dict[str, Any]) -> None:
        digit = str(message.get("digit", "")).strip()
        self.store.record_metric(self.session_id, "ws.dtmf", 1)
        text = DTMF_MAP.get(digit, f"[dtmf] {digit}")
        await self._start_turn(text)

    async def _start_turn(self, text: str) -> None:
        self._cancel_watchdog()
        if self._inflight and not self._inflight.done():
            self._inflight.cancel()
        self._silence_count = 0
        # Deliberately not awaited: the WebSocket loop must stay free to
        # receive an `interrupt` while the agent is speaking.
        self._inflight = asyncio.create_task(self._run_turn(text))

    async def _run_turn(self, text: str) -> None:
        if self.ended:
            return
        self.turn_count += 1
        started = time.perf_counter()
        self._turn_text = ""
        first_token_ms: float | None = None
        try:
            async for event in self.orchestrator.respond(self, text):
                if isinstance(event, TokenEvent):
                    if first_token_ms is None:
                        first_token_ms = (time.perf_counter() - started) * 1000
                        self.store.record_metric(
                            self.session_id, "turn.first_token_ms", first_token_ms
                        )
                    await self._speak(event.text, last=False)
                elif isinstance(event, ToolEvent):
                    if event.name == "send_ops_sms" and event.ok:
                        self.sms_sent += 1
                elif isinstance(event, NoticeEvent):
                    self.store.record_metric(self.session_id, f"notice.{event.kind}", 1)
                elif isinstance(event, EndEvent):
                    await self._close_turn(first_token_ms)
                    await self.finish(event.handoff)
                    return
            await self._close_turn(first_token_ms)
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            self.store.record_metric(self.session_id, "turn.total_ms", elapsed)

    async def _close_turn(self, first_token_ms: float | None) -> None:
        if not self._turn_text:
            # Conversation Relay needs a final token to finish the talk cycle.
            await self._speak("Just a moment.", last=False)
        await self._speak(" ", last=True)
        if self._turn_text:
            self.store.add_turn(
                self.session_id,
                "assistant",
                self._turn_text.strip(),
                {"first_token_ms": first_token_ms},
            )
        question = _last_question_sentence(self._turn_text)
        if question:
            self._last_question = question
            self._start_watchdog()

    async def _speak(self, text: str, last: bool = False) -> None:
        payload = {"type": "text", "token": text, "last": last, "interruptible": True}
        async with self._send_lock:
            await self._send(payload)
        if text:
            self._turn_text += text + " "

    # -- silence ---------------------------------------------------------
    def _start_watchdog(self) -> None:
        self._cancel_watchdog()
        self._watchdog = asyncio.create_task(self._silence_loop())

    def _cancel_watchdog(self) -> None:
        if self._watchdog and not self._watchdog.done():
            self._watchdog.cancel()
        self._watchdog = None

    async def _silence_loop(self) -> None:
        try:
            await asyncio.sleep(self.settings.silence_timeout_s)
            if self.ended:
                return
            self._silence_count += 1
            if self._silence_count > self.settings.silence_max_prompts:
                await self._speak("I'll close the line. Call back when you're ready.", last=False)
                await self._speak(" ", last=True)
                await self.finish({"reason": "no_response", "transfer": False, "tail": self.tail})
                return
            nudge = "Are you still there? " + (self._last_question or "Go ahead when ready.")
            await self._speak(nudge, last=False)
            await self._speak(" ", last=True)
            self._watchdog = asyncio.create_task(self._silence_loop())
        except asyncio.CancelledError:
            return

    # -- end -------------------------------------------------------------
    async def finish(self, handoff: dict[str, Any]) -> None:
        if self.ended:
            return
        self.ended = True
        self._cancel_watchdog()
        reason = str(handoff.get("reason") or "completed")
        payload = {"type": "end", "handoffData": json.dumps(handoff)}
        async with self._send_lock:
            await self._send(payload)
        self.store.end_call(self.session_id, reason, handoff)
        self.store.add_turn(self.session_id, "system", "end", handoff)

    async def on_disconnect(self) -> None:
        self._cancel_watchdog()
        if self._inflight and not self._inflight.done():
            self._inflight.cancel()
        if not self.ended:
            self.store.end_call(self.session_id, "disconnected", {"tail": self.tail})
            self.ended = True

    async def wait_idle(self) -> None:
        if self._inflight:
            try:
                await self._inflight
            except asyncio.CancelledError:
                pass

    # -- prompt context ---------------------------------------------------
    def messages(self) -> list[dict[str, Any]]:
        system = self.orchestrator.system_message(self)
        return [system] + self.history[-MAX_HISTORY:]
