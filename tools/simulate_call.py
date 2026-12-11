#!/usr/bin/env python3
"""Drive a full simulated phone call against the app - no Twilio account needed.

    python tools/simulate_call.py
    python tools/simulate_call.py --scenario critical
    python tools/simulate_call.py --scenario emergency

The script speaks the caller's lines, prints what the agent says, and exits
non-zero if the call does not close cleanly. CI runs it as a smoke test.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

SCENARIOS: dict[str, list[str]] = {
    "nominal": [
        "This is N one two three alpha bravo, I need a preflight.",
        "Confirm documents, all three are on board.",
        "Confirm fuel sump, both tanks clear, no water.",
        "Confirm fuel quantity, gauges read thirty five gallons.",
        "Oil is at seven quarts.",
        "Confirm controls, all three move freely, no binding.",
        "No, the landing light is out.",
        "Tires look good, no bald spots.",
        "Confirm static ports clear, pitot cover is off.",
        "Acknowledged, day VFR works for today.",
    ],
    "critical": [
        "N123AB, preflight.",
        "Confirm documents, they're on board.",
        "No, I found water in the left sump.",
    ],
    "emergency": [
        "N123AB, I'm airborne and I smell smoke in the cockpit.",
    ],
    "grounded": [
        "N456CD for a preflight.",
    ],
}


def run(scenario: str, tail: str | None = None) -> int:
    settings = Settings.from_env().with_overrides(
        store_path=ROOT / "var" / f"sim-{scenario}.db",
        silence_timeout_s=30.0,
    )
    app = create_app(settings)
    lines = SCENARIOS[scenario]
    transcript: list[tuple[str, str]] = []
    ended = False
    handoff: dict = {}

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json(
                {
                    "type": "setup",
                    "sessionId": "VXSIM",
                    "callSid": "CASIM",
                    "from": "+14155550123",
                    "to": "+14155550100",
                    "direction": "inbound",
                    "callType": "PSTN",
                    "callStatus": "RINGING",
                    "customParameters": {"tail": tail} if tail else {},
                }
            )
            for line in lines:
                transcript.append(("caller", line))
                ws.send_json({"type": "prompt", "voicePrompt": line, "last": True})
                while True:
                    message = ws.receive_json()
                    if message.get("type") == "text":
                        if message.get("token", "").strip():
                            transcript.append(("agent", message["token"].strip()))
                        if message.get("last"):
                            break
                    elif message.get("type") == "end":
                        handoff = json.loads(message.get("handoffData") or "{}")
                        ended = True
                        break
                if ended:
                    break

            # The end-of-session message follows the closing token; drain it.
            while not ended:
                message = ws.receive_json()
                if message.get("type") == "end":
                    handoff = json.loads(message.get("handoffData") or "{}")
                    ended = True

        session = app.state.sessions[-1]
        discrepancies = app.state.store.list_discrepancies(session.session_id)
        notifications = app.state.store.list_notifications(session.session_id)

    print(f"\n=== scenario: {scenario} ===")
    for speaker, text in transcript:
        print(f"{speaker:>7}: {text}")
    print(f"\nhandoff: {json.dumps(handoff, ensure_ascii=False)}")
    print(f"discrepancies: {len(discrepancies)}  sms: {len(notifications)}  ended: {ended}")

    failures: list[str] = []
    expected = {
        "nominal": {"ended": True, "discrepancies": 1, "sms": 1, "transfer": False},
        "critical": {"ended": True, "discrepancies": 1, "sms": 1, "transfer": True},
        "emergency": {"ended": True, "discrepancies": 0, "sms": 1, "transfer": True},
        "grounded": {"ended": True, "discrepancies": 0, "sms": 0, "transfer": True},
    }[scenario]
    if expected["ended"] and not ended:
        failures.append("call did not end")
    if len(discrepancies) != expected["discrepancies"]:
        failures.append(f"discrepancies {len(discrepancies)} != {expected['discrepancies']}")
    if len(notifications) != expected["sms"]:
        failures.append(f"sms {len(notifications)} != {expected['sms']}")
    if bool(handoff.get("transfer")) != expected["transfer"]:
        failures.append(f"transfer {handoff.get('transfer')} != {expected['transfer']}")

    if failures:
        print("FAIL: " + "; ".join(failures))
        return 1
    print("OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="nominal", choices=sorted(SCENARIOS))
    parser.add_argument("--tail")
    args = parser.parse_args()
    return run(args.scenario, args.tail)


if __name__ == "__main__":
    raise SystemExit(main())
