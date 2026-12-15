"""Deterministic dialog policy used when no LLM key is configured.

This is not a mock: it is a complete rule-based agent that runs the same tools
as the LLM path. It makes the project demoable and testable offline, and it is
the fallback if the LLM provider times out mid-call.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, AsyncIterator

from .base import Delta, StreamDone, TextDelta, ToolCallRequest

DIGITS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
LETTERS = {
    "alpha": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E",
    "foxtrot": "F", "golf": "G", "hotel": "H", "india": "I", "juliett": "J",
    "kilo": "K", "lima": "L", "mike": "M", "november": "N", "oscar": "O",
    "papa": "P", "quebec": "Q", "romeo": "R", "sierra": "S", "tango": "T",
    "uniform": "U", "victor": "V", "whiskey": "W", "xray": "X",
    "yankee": "Y", "zulu": "Z",
}

PASS_PHRASES = (
    "yes", "yeah", "yep", "yup", "ok", "okay", "good", "checked", "check",
    "clear", "fine", "all set", "affirmative", "confirm", "confirmed", "correct",
    "no damage", "no leaks", "no leak", "no binding", "no cracks", "none",
    "sumped", "between", "full", "positive",
)
FAIL_PHRASES = (
    "no", "nope", "not", "cracked", "crack", "out", "broken", "low", "leak",
    "binding", "damaged", "damage", "fail", "failed", "inop", "inoperative",
    "missing", "water", "sediment", "bald", "stuck", "unable", "can't",
    "cannot", "ground", "flat",
)

ACK_PHRASES = ("acknowledged", "acknowledge", "confirm", "confirmed", "understood", "roger", "copy")

# A caller who opens with "no" and then says something positive is contradicting
# themselves ("no, tires look good"). Guessing either way is wrong: "no" against
# "are the gauges above minimum?" is a real failure, while "no" against "any
# defects?" is a pass. These answers are asked again instead of recorded.
POSITIVE_WORDS = (
    "fine", "good", "okay", "ok", "all set", "works", "working", "no problem",
    "looks great", "perfect", "checked", "clear",
)
DEFECT_WORDS = (
    "crack", "broken", "leak", "bald", "flat", "water", "sediment", "binding",
    "damage", "low", "inop", "missing", "stuck", "fail", "worn", "out of",
    "not working", "no good",
)
NEG_OPENING_RE = re.compile(r"^\s*(no|nope|not)\b")


def extract_tail(text: str) -> str | None:
    if not text:
        return None
    compact = re.sub(r"[^A-Z0-9]", "", text.upper())
    phonetic_tokens = []
    for word in re.findall(r"[a-z]+|\d", text.lower()):
        if word in LETTERS:
            phonetic_tokens.append(LETTERS[word])
        elif word in DIGITS:
            phonetic_tokens.append(DIGITS[word])
        elif word.isdigit():
            phonetic_tokens.append(word)
        elif len(word) == 1:
            phonetic_tokens.append(word.upper())
    phonetic = "".join(phonetic_tokens)
    matches: list[str] = []
    for candidate in (phonetic, compact):
        match = re.search(r"N(\d{1,5})([A-Z]{0,2})", candidate)
        if match:
            matches.append(f"N{match.group(1)}{match.group(2)}")
    if not matches:
        return None
    return max(matches, key=len)


def is_contradiction(lowered: str) -> bool:
    """True for "no, ..." plus a positive word and no defect word (unclear answer)."""
    if not NEG_OPENING_RE.search(lowered):
        return False
    if any(word in lowered for word in DEFECT_WORDS):
        return False
    return any(word in lowered for word in POSITIVE_WORDS)


def parse_verdict(text: str) -> str | None:
    lowered = (text or "").lower().strip()
    if not lowered:
        return None
    if lowered.startswith("[dtmf]"):
        if " fail" in lowered or lowered.rstrip().endswith("2 confirmed"):
            return "fail"
        if "operator" in lowered:
            return None
        return "pass"
    if any(phrase in lowered for phrase in ("unable", "can't check", "cannot check", "not able")):
        return "unable"
    if is_contradiction(lowered):
        return "unclear"
    if any(phrase == lowered or phrase in lowered for phrase in PASS_PHRASES):
        # "no" inside "no damage" was already matched as a pass phrase above.
        if re.search(r"\bnot\b|\bno\b,", lowered) and not any(
            phrase in lowered for phrase in ("no damage", "no leaks", "no leak", "no binding", "no cracks")
        ):
            return "fail"
        return "pass"
    if any(phrase in lowered for phrase in FAIL_PHRASES):
        return "fail"
    return None


def is_acknowledgement(text: str) -> bool:
    lowered = (text or "").lower()
    return any(word in lowered for word in ACK_PHRASES)


NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
}


def _numbers_in(text: str) -> list[float]:
    lowered = (text or "").lower().replace("-", " ")
    found = [float(m) for m in re.findall(r"\b\d+(?:\.\d+)?\b", lowered)]
    words = re.findall(r"[a-z]+", lowered)
    for index, word in enumerate(words):
        if word in NUMBER_WORDS:
            value = NUMBER_WORDS[word]
            nxt = words[index + 1] if index + 1 < len(words) else ""
            if value in {20, 30, 40, 50} and nxt in NUMBER_WORDS and NUMBER_WORDS[nxt] < 10:
                value += NUMBER_WORDS[nxt]
            found.append(float(value))
    return found


def _numeric_verdict(item_id: str, text: str) -> str | None:
    """Quantitative items can be answered with a number instead of yes/no."""
    numbers = _numbers_in(text)
    if not numbers:
        return None
    value = numbers[0]
    if item_id == "oil":
        return "pass" if 5.5 <= value <= 8.5 else "fail"
    if item_id == "fuel_quantity":
        return "pass" if value >= 24 else "fail"
    return None


class PolicyBackend:
    """Rule-based agent: tail lookup -> brief -> checklist -> write-up -> SMS."""

    name = "policy"

    async def astream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, ctx: Any = None
    ) -> AsyncIterator[Delta]:
        user = _last_user_text(messages)
        for delta in self.decide(user, ctx or _NullContext()):
            await asyncio.sleep(0)
            yield delta
        yield StreamDone()

    def decide(self, user: str, ctx: Any) -> list[Delta]:
        if getattr(ctx, "emergency", False):
            return [TextDelta(_close_line(ctx, emergency=True))]
        if getattr(ctx, "escalated", False) and getattr(ctx, "ready_to_end", False):
            return [
                TextDelta(
                    "I've paged the duty mechanic and sent the details. Stay on the line and "
                    "they'll pick up."
                )
            ]

        if ctx.tail is None:
            return self._need_tail(user, ctx)
        if ctx.aircraft is None:
            return [TextDelta("I could not pull that tail up. Give me the N-number again, or tell me the operator.")]
        if ctx.checklist is None:
            return self._brief_and_start(ctx)
        if not ctx.checklist.completed:
            return self._checklist_turn(user, ctx)
        return self._wrap_up(user, ctx)

    # -- stages ---------------------------------------------------------
    def _need_tail(self, user: str, ctx: Any) -> list[Delta]:
        tail = extract_tail(user)
        if tail and tail != getattr(ctx, "tail_candidate", None):
            ctx.tail_candidate = tail
            ctx.tail_missing = False
            return [ToolCallRequest("lookup_aircraft", {"tail": tail}, id="tail_lookup")]
        if getattr(ctx, "tail_missing", False):
            return [
                TextDelta(
                    "I could not pull that tail up in our fleet list. Give me the N-number again, "
                    "or tell me the operator and I'll find it."
                )
            ]
        return [
            TextDelta(
                "Line operations, SkyLog. I can pull the aircraft status, run the preflight "
                "walk-around hands-free, look up an MEL item, and write the discrepancy for you. "
                "What's the tail number?"
            )
        ]

    def _brief_and_start(self, ctx: Any) -> list[Delta]:
        aircraft = ctx.aircraft
        fuel = aircraft.get("fuel", {})
        total = fuel.get("left_gal", 0) + fuel.get("right_gal", 0)
        deferred = aircraft.get("mel_deferrals") or []
        parts = [f"{aircraft['tail']}, {aircraft['type']}."]
        parts.append(
            f"Airworthiness status is current, annual due {aircraft['airworthiness']['annual_due']}."
        )
        if fuel:
            parts.append(
                f"Fuel is {total:.1f} gallons against a {fuel.get('minimum_required_gal', 0):.0f} gallon minimum."
            )
        if deferred:
            parts.append(
                f"One deferred item on the MEL: {deferred[0]['description']}, {deferred[0]['dispatch_condition']}."
            )
        blockers = aircraft.get("dispatch_blockers") or []
        if blockers:
            parts.append("I can't start a preflight on this one: " + "; ".join(blockers) + ".")
            ctx.ready_to_end = True
            return [
                TextDelta(" ".join(parts)),
                ToolCallRequest(
                    "escalate_to_duty",
                    {"reason": "maintenance_escalation", "detail": "; ".join(blockers)},
                    id="grounded_escalation",
                ),
            ]
        parts.append("Let's run the preflight walk-around. Answer out loud, and I'll read back anything critical.")
        return [
            TextDelta(" ".join(parts)),
            ToolCallRequest("start_checklist", {"kind": "preflight"}, id="start_checklist"),
        ]

    def _checklist_turn(self, user: str, ctx: Any) -> list[Delta]:
        checklist = ctx.checklist
        item = checklist.current
        if item is None:
            return [TextDelta("That completes the checklist.")]

        lowered = (user or "").lower()
        if any(word in lowered for word in ("repeat", "say again", "what was that")):
            return [TextDelta(self._ask_item(item, repeat=True))]

        if getattr(ctx, "awaiting_answer_for", None) != item.id:
            ctx.awaiting_answer_for = item.id
            return [TextDelta(self._ask_item(item))]

        verdict = parse_verdict(user)
        if verdict == "unclear":
            # Do not guess from a contradictory answer: ask once, in the item's own words.
            ctx.awaiting_answer_for = item.id
            return [
                TextDelta(
                    f"I heard both a no and an okay, and I log exactly what you say. "
                    f"{item.section}. {item.prompt} Is it good, or is there a defect?"
                )
            ]
        if verdict is None:
            verdict = _numeric_verdict(item.id, user)
        if verdict is None:
            return [
                TextDelta(
                    f"Just so I log it right: {item.prompt} Say yes, no, or unable."
                )
            ]
        ctx.awaiting_answer_for = None
        return [
            ToolCallRequest(
                "record_checklist_item",
                {
                    "item_id": item.id,
                    "verdict": verdict,
                    "caller_said": user,
                    "note": user,
                },
                id=f"record_{item.id}",
            )
        ]

    def _ask_item(self, item: Any, repeat: bool = False) -> str:
        prefix = "Again: " if repeat else ""
        suffix = " Say confirm with the item name when it's good." if item.readback else ""
        return f"{prefix}{item.section}. {item.prompt}{suffix}"

    def _wrap_up(self, user: str, ctx: Any) -> list[Delta]:
        checklist = ctx.checklist
        failed = checklist.failed_items()

        if failed and not ctx.discrepancy_ids:
            item = failed[0]
            ata = str(item.get("ata") or "")
            if ata.startswith("33") and not getattr(ctx, "mel_checked", False):
                ctx.mel_checked = True
                return [
                    ToolCallRequest(
                        "lookup_mel",
                        {"query": f"{ata} {checklist.answers[item['item_id']]['note'] or 'landing light'}"},
                        id="mel_lookup",
                    )
                ]
            mel_ref = getattr(ctx, "mel_ref", None)
            if mel_ref and not getattr(ctx, "mel_acknowledged", False):
                asked_turn = getattr(ctx, "mel_ack_turn", None)
                if is_acknowledgement(user) and asked_turn is not None and ctx.turn_count > asked_turn:
                    ctx.mel_acknowledged = True
                else:
                    ctx.mel_ack_turn = ctx.turn_count
                    return [
                        TextDelta(
                            "Before I defer it I need you to acknowledge the dispatch condition out loud. "
                            "Say acknowledged if that works for today's flight."
                        )
                    ]
            severity = "grounding" if item.get("criticality") == "critical" else "normal"
            return [
                ToolCallRequest(
                    "create_discrepancy",
                    {
                        "title": f"Preflight: {checklist.answers[item['item_id']]['note'] or item['item_id']}".strip()[:120],
                        "description": f"Reported by caller during {checklist.name}.",
                        "severity": severity,
                        "ata": ata or None,
                        "mel_ref": mel_ref,
                        "acknowledged_condition": bool(mel_ref and getattr(ctx, "mel_acknowledged", False)),
                    },
                    id="create_discrepancy",
                )
            ]

        if checklist.blocked and not ctx.escalated:
            return [
                ToolCallRequest(
                    "escalate_to_duty",
                    {"reason": "maintenance_escalation", "detail": "critical preflight item failed"},
                    id="escalate",
                )
            ]

        if ctx.discrepancy_ids and not ctx.sms_sent:
            entries = ", ".join(f"D-{d}" for d in ctx.discrepancy_ids)
            return [
                ToolCallRequest(
                    "send_ops_sms",
                    {
                        "message": (
                            f"{ctx.tail}: preflight write-up {entries} filed by voice. "
                            f"{'Aircraft not released. ' if checklist.blocked else ''}"
                            "Please review in the log."
                        )
                    },
                    id="sms",
                )
            ]

        ctx.ready_to_end = True
        return [TextDelta(self._summary(ctx, failed))]

    def _summary(self, ctx: Any, failed: list[dict[str, Any]]) -> str:
        if failed:
            entries = ", ".join(f"D-{d}" for d in ctx.discrepancy_ids) or "the write-up"
            line = (
                f"Preflight is done. I filed {entries} as a draft for the duty mechanic. "
                f"{'This aircraft is not released - do not dispatch. ' if ctx.checklist.blocked else ''}"
            )
        else:
            line = "Preflight is complete, all items recorded. "
        if ctx.sms_sent:
            line += "Operations has the summary by text. "
        line += "Nothing here is a maintenance sign-off. Fly safe."
        return line


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def _close_line(ctx: Any, emergency: bool = False) -> str:
    if emergency:
        return (
            "I've paged the duty mechanic and flagged this call as an emergency. "
            "Keep the aircraft on the ground or keep flying it - whichever keeps you safe. "
            "Stay on the line."
        )
    return "Understood. The line is open if you need anything else."


class _NullContext:
    tail = None
    aircraft = None
    checklist = None
    discrepancy_ids: list[int] = []
    sms_sent = 0
    escalated = False
    emergency = False
