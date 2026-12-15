#!/usr/bin/env python3
"""Render docs/architecture.png from the same layout the docs describe.

Kept in the repo so the diagram is reproducible rather than hand-drawn:
    python tools/make_diagrams.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "architecture.png"

SANS = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
MONO = "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf"

W, H = 1800, 1000
INK = (15, 23, 42)
MUTED = (91, 100, 120)
LINE = (203, 213, 225)
ACCENT = (14, 116, 144)
SOFT = (241, 245, 249)
WARN = (180, 83, 9)


def font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(MONO if mono else SANS, size)


def box(d: ImageDraw.ImageDraw, xy, title, lines, fill=(255, 255, 255), accent=ACCENT, radius=14):
    x0, y0, x1, y1 = xy
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=LINE, width=2)
    d.rounded_rectangle((x0, y0, x0 + 6, y1), radius=3, fill=accent)
    d.text((x0 + 22, y0 + 16), title, font=font(25), fill=INK)
    y = y0 + 54
    for line in lines:
        d.text((x0 + 22, y), line, font=font(19), fill=MUTED)
        y += 27


def arrow(d: ImageDraw.ImageDraw, start, end, label="", color=MUTED, dashed=False):
    d.line([start, end], fill=color, width=3)
    (x0, y0), (x1, y1) = start, end
    if abs(x1 - x0) > abs(y1 - y0):
        s = 1 if x1 > x0 else -1
        d.polygon([(x1, y1), (x1 - 12 * s, y1 - 7), (x1 - 12 * s, y1 + 7)], fill=color)
    else:
        s = 1 if y1 > y0 else -1
        d.polygon([(x1, y1), (x1 - 7, y1 - 12 * s), (x1 + 7, y1 - 12 * s)], fill=color)
    if label:
        mx, my = (x0 + x1) // 2, (y0 + y1) // 2
        tw = d.textlength(label, font=font(17))
        d.rectangle((mx - tw / 2 - 6, my - 12, mx + tw / 2 + 6, my + 12), fill=(255, 255, 255))
        d.text((mx - tw / 2, my - 10), label, font=font(17), fill=MUTED)


img = Image.new("RGB", (W, H), (255, 255, 255))
d = ImageDraw.Draw(img)

d.text((60, 48), "SkyLog Voice — call path", font=font(40), fill=INK)
d.text(
    (60, 102),
    "Twilio Conversation Relay carries the speech; FastAPI owns the protocol, the tools and the safety rules.",
    font=font(22),
    fill=MUTED,
)

box(d, (60, 180, 330, 300), "Caller (PSTN)", ["pilot, instructor,", "ramp crew — one hand free"], accent=WARN)
box(d, (60, 360, 330, 520), "Twilio number", ["Conversation Relay:", "Deepgram STT · ElevenLabs TTS", "turn-taking · barge-in · DTMF"], accent=WARN)
box(d, (410, 180, 760, 330), "/twiml/inbound", ['<Connect action="/twiml/action">', '<ConversationRelay url="wss://…/ws"', "dtmfDetection · interruptible=any"], accent=ACCENT)
box(d, (410, 380, 760, 530), "wss://…/ws", ["CallSession: setup · prompt ·", "interrupt · dtmf · error", "silence watchdog · reconnect"], accent=ACCENT)
box(d, (840, 380, 1190, 530), "AgentOrchestrator", ["streaming tool loop", "sentence guardrails", "emergency pre-check"], accent=(30, 64, 175))
box(d, (1270, 180, 1620, 330), "LLM backend", ["OpenAI · Anthropic · Gemini", "or the offline policy", "(the demo needs no key)"], accent=(30, 64, 175))
box(d, (1270, 380, 1620, 610), "Toolbox (9 tools)", ["lookup_aircraft · lookup_mel", "start_checklist · record_item", "create_discrepancy · send_sms", "weather · escalate · end_call", "→ the only way the record changes"], accent=(5, 122, 85))
box(d, (410, 640, 1190, 800), "SQLite audit trail", ["calls · turns · discrepancy drafts · SMS · per-stage latency", "readable at /metrics and on the landing page"], accent=(71, 85, 105))
box(d, (1270, 700, 1620, 860), "Duty mechanic", ["summary SMS + <Dial> transfer", "on grounding items and emergencies"], accent=WARN)

arrow(d, (195, 300), (195, 360), "dial")
arrow(d, (330, 420), (410, 250), "webhook")
arrow(d, (585, 330), (585, 380), "connect")
arrow(d, (760, 455), (840, 455), "caller text")
arrow(d, (1190, 430), (1270, 300), "rounds")
arrow(d, (1190, 480), (1270, 480), "tool calls")
arrow(d, (1445, 610), (1445, 700), "page / SMS")
arrow(d, (840, 530), (700, 640), "write")
arrow(d, (1015, 530), (1015, 640), "write")

d.text((60, 880), "147+ automated tests · 4 end-to-end calls over the real WebSocket protocol · no Twilio account needed to run them",
       font=font(20), fill=MUTED)
d.text((60, 918), "Guardrails are code, not prompt text: read-back in the tool, MEL acknowledgement before a deferral, claims sanitised before speech.",
       font=font(20), fill=MUTED)
d.text((60, 956), "github.com/jin010511/Skylog-voice · MIT", font=font(20, mono=True), fill=ACCENT)

img.save(OUT)
print("wrote", OUT, img.size)
