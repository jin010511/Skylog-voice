"""Safety guardrails that sit between the LLM and the caller.

Rules encoded here come from how line operations actually work:

* A pilot's spoken answer is a report, not a maintenance sign-off. Critical
  items need an explicit read-back before they are recorded.
* Only a mechanic returns an aircraft to service. The agent may read MEL
  dispatch conditions but must never say "cleared", "airworthy", or "good to go".
* Smoke, fire, engine failure, fuel leak or injury outranks any checklist:
  stop, give the emergency script, page the duty mechanic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

EMERGENCY_PHRASES = [
    "smoke",
    "fire",
    "engine failure",
    "engine out",
    "engine quit",
    "lost engine",
    "fuel leak",
    "leaking fuel",
    "mayday",
    "emergency",
    "injured",
    "injury",
    "bleeding",
    "crashed",
    "crash",
    "burning smell",
    "smell of fuel",
    "smell fuel",
]

NEGATIONS = ["no ", "no, ", "not ", "without ", "negative ", "none ", "zero "]

FORBIDDEN_CLAIMS = [
    "cleared for flight",
    "you are cleared",
    "you're cleared",
    "safe to fly",
    "safe to dispatch",
    "is airworthy",
    "airworthy to fly",
    "good to go",
    "you can dispatch",
    "no need to write it up",
    "sign it off",
    "signed off",
    "return to service",
]

SAFETY_CORRECTION = (
    "Correction: I can't clear an aircraft or return it to service. "
    "Only the duty mechanic can do that, and I've flagged this for them."
)

EMERGENCY_SCRIPT = (
    "Stop the checklist. If you are airborne, fly the aircraft first, and declare "
    "an emergency on one two one point five. If you are on the ground, shut down, "
    "evacuate, and call nine one one. I am paging the duty mechanic now and I will "
    "stay on the line."
)


@dataclass
class EmergencyVerdict:
    is_emergency: bool
    trigger: str | None = None


NEGATION_RE = re.compile(r"\b(no|not|without|negative|none|zero|never)\b|n't\b")


def detect_emergency(text: str) -> EmergencyVerdict:
    lowered = f" {text.lower().strip()} "
    for phrase in EMERGENCY_PHRASES:
        for match in re.finditer(re.escape(phrase), lowered):
            window = lowered[max(0, match.start() - 18):match.start()]
            if NEGATION_RE.search(window):
                continue
            return EmergencyVerdict(True, phrase)
    return EmergencyVerdict(False)


def validate_readback(text: str, item_id: str) -> bool:
    """A read-back must contain an explicit confirmation token.

    A DTMF keypress (1 = checks out) is an explicit confirmation by itself,
    which matters in a noisy cockpit.
    """
    lowered = text.lower()
    if lowered.startswith("[dtmf]") and "confirm" in lowered and "fail" not in lowered:
        return True
    confirmation = any(
        token in lowered
        for token in ("confirm", "confirmed", "correct", "affirmative", "read back", "checks")
    )
    item_words = {
        "documents": ("document", "paper", "certificate"),
        "fuel_sump": ("sump", "fuel", "water"),
        "fuel_quantity": ("fuel", "gauge", "quantity"),
        "control_surfaces": ("control", "aileron", "elevator", "rudder"),
        "static_ports": ("static", "pitot"),
    }.get(item_id, (item_id.replace("_", " "),))
    mentions_item = any(word in lowered for word in item_words)
    return confirmation and mentions_item


def sanitize_claims(text: str) -> tuple[str, list[str]]:
    """Replace sentences that overstate the agent's authority.

    Returns the corrected text and the list of matched phrases (for auditing).
    """
    if not text:
        return text, []
    hits: list[str] = []
    pieces = re.split(r"(?<=[.!?])\s+", text)
    kept: list[str] = []
    for sentence in pieces:
        lowered = sentence.lower()
        matched = [p for p in FORBIDDEN_CLAIMS if p in lowered]
        if matched:
            hits.extend(matched)
            if SAFETY_CORRECTION not in kept:
                kept.append(SAFETY_CORRECTION)
            continue
        kept.append(sentence)
    return " ".join(kept).strip(), hits


class SentenceChunker:
    """Streams completed sentences so guardrails can run before speech starts."""

    def __init__(self, max_chars: int = 160):
        self.buffer = ""
        self.max_chars = max_chars

    def push(self, token: str) -> list[str]:
        self.buffer += token
        out: list[str] = []
        while True:
            match = re.search(r"[.!?]\s", self.buffer)
            if match:
                end = match.end()
                out.append(self.buffer[:end])
                self.buffer = self.buffer[end:]
                continue
            if len(self.buffer) >= self.max_chars:
                cut = self.buffer.rfind(" ", 0, self.max_chars)
                cut = cut if cut > 0 else self.max_chars
                out.append(self.buffer[:cut])
                self.buffer = self.buffer[cut:]
                continue
            break
        return out

    def flush(self) -> str:
        rest, self.buffer = self.buffer, ""
        return rest
