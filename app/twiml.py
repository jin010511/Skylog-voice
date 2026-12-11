"""TwiML generation for the SkyLog Voice phone line.

The inbound call is handed to Conversation Relay. When the relay session ends,
Twilio requests the `action` URL; there we either transfer to the duty
mechanic (safety escalation) or say goodbye.
"""

from __future__ import annotations

import json
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from .config import Settings

WELCOME = (
    "SkyLog, line operations. Tell me the tail number and whether this is a "
    "preflight, an in-flight discrepancy, or a maintenance question."
)

HINTS = (
    "N-number, squawk, MEL, minimum equipment list, airworthiness, preflight, "
    "fuel sump, control surface, static port, pitot heat, alternator, mag check, "
    "duty mechanic, discrepancy, deferral, day VFR"
)


def _cr_element(settings: Settings, tail: str | None, welcome: str | None) -> str:
    greeting = welcome or WELCOME
    attrs = {
        "url": settings.ws_url,
        "welcomeGreeting": greeting,
        "welcomeGreetingInterruptible": "any",
        "language": settings.language,
        "ttsProvider": settings.tts_provider,
        "voice": settings.voice,
        "transcriptionProvider": settings.transcription_provider,
        "interruptible": "any",
        "interruptSensitivity": "medium",
        "reportInputDuringAgentSpeech": "dtmf",
        "dtmfDetection": "true",
        "speechTimeout": "auto",
        "echoPromptFiltering": "true",
        "ignoreBackchannel": "true",
        "hints": HINTS,
        "events": "tokens-played",
        "applicationReconnect": "true",
    }
    rendered = " ".join(f"{k}={quoteattr(str(v))}" for k, v in attrs.items())
    children = ""
    if tail:
        children = f'<Parameter name="tail" value={quoteattr(tail)}/>'
    return f"<ConversationRelay {rendered}>{children}</ConversationRelay>"


def inbound_twiml(settings: Settings, tail: str | None = None, welcome: str | None = None) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Connect "
        f"action={quoteattr(settings.action_url)} method=\"POST\">"
        f"{_cr_element(settings, tail, welcome)}"
        "</Connect></Response>"
    )


def outbound_twiml(settings: Settings, to: str, tail: str | None = None, welcome: str | None = None) -> str:
    """Used by the hosted trigger endpoint (`POST /call`) to dial a judge."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Connect "
        f"action={quoteattr(settings.action_url)} method=\"POST\">"
        f"{_cr_element(settings, tail, welcome)}"
        "</Connect></Response>"
    )


def parse_handoff(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {"summary": raw}
    return data if isinstance(data, dict) else {"summary": str(data)}


def action_twiml(settings: Settings, handoff: dict[str, Any] | None) -> str:
    """Runs after the Conversation Relay session hands the call back."""
    handoff = handoff or {}
    transfer = bool(handoff.get("transfer")) or handoff.get("reason") in {
        "maintenance_escalation",
        "emergency",
    }
    if transfer:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            "<Say voice=\"Polly.Joanna\">Copy that. Connecting you to the duty mechanic now. Stay on the line.</Say>"
            f"<Dial timeout=\"30\" callerId={quoteattr(settings.twilio_from_number or '')}>"
            f"{escape(settings.duty_phone)}</Dial>"
            "<Say voice=\"Polly.Joanna\">The duty mechanic did not pick up. Your entry is saved and operations has been paged. Do not dispatch until you hear back.</Say>"
            "<Hangup/>"
            "</Response>"
        )

    closing = handoff.get("closing") or "Log entry saved. Fly safe."
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Say voice="Polly.Joanna">{escape(str(closing))}</Say>'
        "<Hangup/>"
        "</Response>"
    )


def error_twiml(message: str = "We could not reach the voice agent. Please call back in a moment.") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Say voice="Polly.Joanna">{escape(message)}</Say>'
        "<Hangup/>"
        "</Response>"
    )
