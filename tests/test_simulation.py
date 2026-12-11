from __future__ import annotations

from tests.conftest import drive_call

NOMINAL = [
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
]


def agent_text(transcript):
    return " ".join(t["text"] for t in transcript if t["role"] == "agent")


def test_nominal_call_completes_with_deferral(client, app):
    transcript, handoff = drive_call(client, NOMINAL)
    text = agent_text(transcript)
    assert handoff["reason"] == "checklist_complete"
    assert handoff["transfer"] is False
    assert handoff["blocked"] is False
    assert "Landing light" in text or "landing light" in text
    assert "day vfr" in text.lower()

    session = app.state.sessions[-1]
    discrepancies = app.state.store.list_discrepancies(session.session_id)
    assert len(discrepancies) == 1
    assert discrepancies[0]["mel_ref"] == "MEL-33-41"
    assert discrepancies[0]["severity"] == "normal"
    assert len(app.state.store.list_notifications(session.session_id)) == 1


def test_critical_failure_blocks_and_transfers(client, app):
    lines = [
        "N123AB, preflight.",
        "Confirm documents, they're on board.",
        "No, I found water in the left sump.",
    ]
    transcript, handoff = drive_call(client, lines)
    assert handoff["transfer"] is True
    assert handoff["blocked"] is True
    assert handoff["reason"] == "maintenance_escalation"
    text = agent_text(transcript)
    assert "not released" in text.lower()

    session = app.state.sessions[-1]
    discrepancies = app.state.store.list_discrepancies(session.session_id)
    assert discrepancies[0]["severity"] == "grounding"
    assert session.escalated is True


def test_emergency_stops_the_call(client, app):
    transcript, handoff = drive_call(client, ["N123AB, I'm airborne and I smell smoke."])
    text = agent_text(transcript)
    assert handoff["reason"] == "emergency"
    assert handoff["transfer"] is True
    assert "one two one point five" in text
    assert "nine one one" in text
    session = app.state.sessions[-1]
    assert app.state.store.list_discrepancies(session.session_id) == []
    assert app.state.store.list_notifications(session.session_id)


def test_grounded_aircraft_is_not_dispatched(client, app):
    transcript, handoff = drive_call(client, ["N456CD for a preflight."])
    text = agent_text(transcript)
    assert handoff["transfer"] is True
    assert "can't start a preflight" in text
    session = app.state.sessions[-1]
    assert session.checklist is None


def test_unknown_tail_then_recovery(client):
    transcript, handoff = drive_call(
        client,
        ["N999ZZ preflight", "Sorry, N123AB.", "Confirm documents, on board."],
        expect_end=False,
    )
    text = agent_text(transcript)
    assert "could not pull that tail up" in text
    assert handoff.get("tail") == "N123AB" or "N123AB" in text
