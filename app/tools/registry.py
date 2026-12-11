"""Tool definitions the voice agent can call.

Each tool is deliberately small, returns JSON-serialisable data, and fails
loudly (ok=False) instead of guessing. The safety-critical ones - checklist
recording and MEL deferral - enforce read-back inside the tool so a prompt
regression cannot skip it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..agent.checklist import Checklist, build_checklist
from ..agent.guardrails import validate_readback
from ..services import FleetService, MelService, WeatherService
from ..store import Store


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_json(self) -> str:
        payload = {"ok": self.ok, **self.data}
        if self.error:
            payload["error"] = self.error
        return json.dumps(payload, ensure_ascii=False)


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_aircraft",
            "description": "Look up an aircraft by tail number: airworthiness, fuel, open discrepancies, MEL deferrals.",
            "parameters": {
                "type": "object",
                "properties": {"tail": {"type": "string", "description": "Tail number, e.g. N123AB"}},
                "required": ["tail"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_mel",
            "description": "Search the operator MEL for the dispatch conditions of an inoperative item.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Item or ATA chapter, e.g. 'landing light'"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_checklist",
            "description": "Start a checklist (preflight) and return the first item to read to the caller.",
            "parameters": {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": ["preflight"]}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_checklist_item",
            "description": "Record the caller's answer for the current checklist item. Critical items require an explicit read-back in caller_said.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["pass", "fail", "na", "unable"]},
                    "caller_said": {"type": "string", "description": "Verbatim caller answer, used for read-back validation"},
                    "note": {"type": "string"},
                },
                "required": ["item_id", "verdict", "caller_said"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_discrepancy",
            "description": "Write a discrepancy / maintenance log entry draft. Returns the entry id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "severity": {"type": "string", "enum": ["normal", "grounding", "aog"]},
                    "ata": {"type": "string"},
                    "mel_ref": {"type": "string"},
                    "acknowledged_condition": {
                        "type": "boolean",
                        "description": "True only after the caller repeated the MEL dispatch condition",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_ops_sms",
            "description": "Send the duty mechanic / operations a short SMS summary.",
            "parameters": {
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather_brief",
            "description": "Read the current weather brief for an airport station.",
            "parameters": {
                "type": "object",
                "properties": {"station": {"type": "string"}},
                "required": ["station"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_duty",
            "description": "Page the duty mechanic and transfer the call.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "enum": ["maintenance_escalation", "emergency", "caller_request"]},
                    "detail": {"type": "string"},
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "end_call",
            "description": "Close the call: save the closing line, hand control back to TwiML, optionally trigger a transfer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "closing": {"type": "string", "description": "Last sentence to say to the caller"},
                    "transfer": {"type": "boolean"},
                },
                "required": ["closing"],
            },
        },
    },
]


class Toolbox:
    def __init__(
        self,
        store: Store,
        fleet: FleetService,
        mel: MelService,
        weather: WeatherService,
        notifier: Any,
    ):
        self.store = store
        self.fleet = fleet
        self.mel = mel
        self.weather = weather
        self.notifier = notifier
        self._handlers: dict[str, Callable[[dict[str, Any], Any], Awaitable[ToolResult]]] = {
            "lookup_aircraft": self._lookup_aircraft,
            "lookup_mel": self._lookup_mel,
            "start_checklist": self._start_checklist,
            "record_checklist_item": self._record_checklist_item,
            "create_discrepancy": self._create_discrepancy,
            "send_ops_sms": self._send_ops_sms,
            "get_weather_brief": self._get_weather,
            "escalate_to_duty": self._escalate,
            "end_call": self._end_call,
        }

    @property
    def specs(self) -> list[dict[str, Any]]:
        return TOOL_SPECS

    async def call(self, name: str, arguments: dict[str, Any], ctx: Any) -> ToolResult:
        handler = self._handlers.get(name)
        if handler is None:
            return ToolResult(False, error=f"unknown tool: {name}")
        try:
            return await handler(arguments or {}, ctx)
        except Exception as exc:  # keep the call alive on tool failure
            return ToolResult(False, error=f"{type(exc).__name__}: {exc}")

    # -- handlers -------------------------------------------------------
    async def _lookup_aircraft(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        tail = str(args.get("tail", "")).strip()
        if not tail:
            return ToolResult(False, error="tail number required")
        aircraft = self.fleet.lookup(tail)
        if not aircraft:
            ctx.tail_missing = True
            return ToolResult(
                True,
                {
                    "found": False,
                    "tail": self.fleet.normalize_tail(tail),
                    "known_tails": self.fleet.knowntails(),
                },
            )
        ctx.tail = aircraft["tail"]
        ctx.aircraft = aircraft
        ctx.tail_missing = False
        self.store.update_call(ctx.session_id, tail=aircraft["tail"])
        return ToolResult(True, {"found": True, "aircraft": aircraft})

    async def _lookup_mel(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        query = str(args.get("query", ""))
        matches = self.mel.search(query)
        if not matches:
            return ToolResult(True, {"found": False, "query": query})
        if len(matches) == 1:
            ctx.mel_ref = matches[0]["ref"]
        return ToolResult(True, {"found": True, "matches": matches})

    async def _start_checklist(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        kind = args.get("kind") or "preflight"
        checklist = build_checklist(kind, ctx.settings.data_dir)
        ctx.checklist = checklist
        current = checklist.current
        return ToolResult(
            True,
            {
                "checklist": checklist.name,
                "kind": checklist.kind,
                "progress": checklist.progress,
                "first_item": None
                if current is None
                else {
                    "id": current.id,
                    "section": current.section,
                    "prompt": current.prompt,
                    "criticality": current.criticality,
                    "readback": current.readback,
                },
            },
        )

    async def _record_checklist_item(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        checklist: Checklist | None = getattr(ctx, "checklist", None)
        if checklist is None:
            return ToolResult(False, error="no checklist in progress")
        item_id = str(args.get("item_id", ""))
        verdict = str(args.get("verdict", "")).lower()
        caller_said = str(args.get("caller_said", ""))
        current = checklist.current
        if current and current.readback and verdict == "pass":
            if not validate_readback(caller_said, current.id):
                return ToolResult(
                    True,
                    {
                        "status": "readback_required",
                        "item_id": current.id,
                        "prompt": (
                            f"For the log, say back: {current.id.replace('_', ' ')} confirmed. "
                            "I need that read-back before I record it."
                        ),
                    },
                )
        try:
            outcome = checklist.answer(item_id, verdict, str(args.get("note", "")))
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, {"status": "recorded", **outcome})

    async def _create_discrepancy(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        tail = getattr(ctx, "tail", None)
        if not tail:
            return ToolResult(False, error="tail number required before writing a discrepancy")
        mel_ref = args.get("mel_ref") or None
        if mel_ref and not args.get("acknowledged_condition"):
            entry = self.mel.get(str(mel_ref))
            if entry:
                return ToolResult(
                    True,
                    {
                        "status": "readback_required",
                        "mel_ref": entry["ref"],
                        "dispatch_condition": entry["dispatch_condition"],
                    },
                )
        severity = args.get("severity", "normal")
        if severity not in {"normal", "grounding", "aog"}:
            severity = "normal"
        entry_id = self.store.add_discrepancy(
            session_id=ctx.session_id,
            tail=tail,
            title=str(args.get("title", "Unspecified discrepancy")),
            description=str(args.get("description", "")),
            severity=severity,
            ata=args.get("ata"),
            mel_ref=str(mel_ref) if mel_ref else None,
        )
        ctx.discrepancy_ids.append(entry_id)
        if severity in {"grounding", "aog"}:
            ctx.grounded = True
        return ToolResult(
            True, {"status": "draft_saved", "discrepancy_id": entry_id, "severity": severity}
        )

    async def _send_ops_sms(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        message = str(args.get("message", "")).strip()
        if not message:
            return ToolResult(False, error="message required")
        result = await self.notifier.send(ctx.session_id, ctx.settings.duty_phone, message)
        ctx.sms_sent = ctx.sms_sent + 1
        return ToolResult(True, result)

    async def _get_weather(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        station = str(args.get("station", "")).strip()
        brief = self.weather.brief(station)
        if not brief:
            return ToolResult(True, {"found": False, "station": station})
        return ToolResult(True, {"found": True, "brief": brief})

    async def _escalate(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        reason = args.get("reason", "maintenance_escalation")
        ctx.escalated = True
        ctx.escalation_reason = reason
        return ToolResult(
            True,
            {
                "status": "escalated",
                "reason": reason,
                "transfer": True,
                "duty_phone": ctx.settings.duty_phone,
            },
        )

    async def _end_call(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        ctx.ready_to_end = True
        closing = str(args.get("closing") or "Log entry saved. Fly safe.")
        if args.get("transfer"):
            ctx.escalated = True
            ctx.escalation_reason = ctx.escalation_reason or "caller_request"
        return ToolResult(True, {"status": "closing", "closing": closing})
