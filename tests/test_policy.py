from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.llm.policy import (
    PolicyBackend,
    extract_tail,
    is_acknowledgement,
    parse_verdict,
    _numeric_verdict,
)


@dataclass
class Ctx:
    tail: str | None = None
    tail_candidate: str | None = None
    aircraft: dict[str, Any] | None = None
    checklist: Any = None
    awaiting_answer_for: str | None = None
    discrepancy_ids: list[int] = field(default_factory=list)
    sms_sent: int = 0
    escalated: bool = False
    escalation_reason: str | None = None
    emergency: bool = False
    grounded: bool = False
    ready_to_end: bool = False
    mel_checked: bool = False
    mel_ref: str | None = None
    mel_acknowledged: bool = False
    mel_ack_turn: int | None = None
    turn_count: int = 0


def test_tail_from_digits():
    assert extract_tail("N123AB") == "N123AB"


def test_tail_from_spelled_digits():
    assert extract_tail("N one two three alpha bravo") == "N123AB"


def test_tail_from_phonetic():
    assert extract_tail("november four five six charlie delta") == "N456CD"


def test_tail_with_spaces():
    assert extract_tail("tail is N 789 echo foxtrot") == "N789EF"


def test_no_tail_in_greeting():
    assert extract_tail("hi, I need a preflight") is None


def test_parse_yes_no():
    assert parse_verdict("yes") == "pass"
    assert parse_verdict("no, it's cracked") == "fail"


def test_parse_negated_bad_news():
    assert parse_verdict("tires look good, no bald spots") == "pass"
    assert parse_verdict("no leaks") == "pass"


def test_parse_contradictory_answer_is_asked_again():
    # "no" + a positive word is ambiguous: asking beats guessing in either direction.
    assert parse_verdict("No, tires look good") == "unclear"
    assert parse_verdict("no, it's fine") == "unclear"
    assert parse_verdict("Nope, all good up front") == "unclear"


def test_contradiction_with_a_defect_stays_a_failure():
    assert parse_verdict("no, it's cracked") == "fail"
    assert parse_verdict("No, I found water in the left sump") == "fail"
    assert parse_verdict("no, the landing light is out") == "fail"


def test_bare_no_is_a_failure():
    assert parse_verdict("no") == "fail"
    assert parse_verdict("nope") == "fail"


def test_parse_unable():
    assert parse_verdict("I'm unable to check that") == "unable"


def test_parse_dtmf():
    assert parse_verdict("[dtmf] 1 confirmed, it checks out") == "pass"
    assert parse_verdict("[dtmf] 2 confirmed, it failed") == "fail"


def test_parse_unknown():
    assert parse_verdict("hmm, hold on") is None


def test_numeric_oil():
    assert _numeric_verdict("oil", "seven quarts") == "pass"
    assert _numeric_verdict("oil", "7") == "pass"
    assert _numeric_verdict("oil", "four quarts") == "fail"


def test_numeric_fuel():
    assert _numeric_verdict("fuel_quantity", "thirty five gallons") == "pass"
    assert _numeric_verdict("fuel_quantity", "18 gallons") == "fail"


def test_numeric_ignored_for_other_items():
    assert _numeric_verdict("documents", "three documents") is None


def test_acknowledgement_words():
    assert is_acknowledgement("acknowledged, day VFR works")
    assert is_acknowledgement("roger that")
    assert not is_acknowledgement("no thanks")


def test_policy_asks_for_tail():
    backend = PolicyBackend()
    deltas = backend.decide("hello", Ctx())
    assert "tail number" in deltas[0].text


def test_policy_calls_lookup_once():
    ctx = Ctx()
    first = PolicyBackend().decide("N123AB", ctx)
    assert first[0].name == "lookup_aircraft"
    second = PolicyBackend().decide("N123AB", ctx)
    assert not hasattr(second[0], "name")


def test_policy_reports_grounded_aircraft():
    ctx = Ctx(
        tail="N456CD",
        aircraft={
            "tail": "N456CD",
            "type": "Cirrus SR20",
            "airworthiness": {"status": "airworthy", "annual_due": "2027-06-02"},
            "fuel": {"left_gal": 24, "right_gal": 24, "minimum_required_gal": 30},
            "mel_deferrals": [],
            "dispatch_blockers": ["open grounding discrepancy D-2291: Pitot heat inoperative"],
        },
    )
    deltas = PolicyBackend().decide("N456CD", ctx)
    text = " ".join(d.text for d in deltas if hasattr(d, "text"))
    assert "can't start a preflight" in text
    assert any(getattr(d, "name", "") == "escalate_to_duty" for d in deltas)


def test_policy_starts_checklist_after_brief():
    ctx = Ctx(
        tail="N123AB",
        aircraft={
            "tail": "N123AB",
            "type": "Cessna 172S",
            "airworthiness": {"status": "airworthy", "annual_due": "2027-03-14"},
            "fuel": {"left_gal": 18.5, "right_gal": 17, "minimum_required_gal": 24},
            "mel_deferrals": [],
            "dispatch_blockers": [],
        },
    )
    deltas = PolicyBackend().decide("go", ctx)
    assert any(getattr(d, "name", "") == "start_checklist" for d in deltas)
    assert any("Cessna 172S" in getattr(d, "text", "") for d in deltas)


def test_policy_asks_again_instead_of_recording_a_contradiction():
    from app.agent.checklist import Checklist, ChecklistItem
    from app.llm.base import TextDelta, ToolCallRequest

    checklist = Checklist(
        kind="preflight",
        name="Preflight",
        items=[ChecklistItem(id="tires", section="Landing gear.", prompt="Tires look good?", readback=False)],
    )
    aircraft = {
        "tail": "N123AB",
        "type": "Cessna 172S Skyhawk",
        "airworthiness": {"status": "airworthy", "annual_due": "2027-03-14"},
        "fuel": {"left_gal": 18.0, "right_gal": 17.5, "minimum_required_gal": 24},
        "mel_deferrals": [],
        "dispatch_blockers": [],
    }
    ctx = Ctx(tail="N123AB", aircraft=aircraft, checklist=checklist, awaiting_answer_for="tires")
    deltas = PolicyBackend().decide("No, tires look good", ctx)
    assert isinstance(deltas[0], TextDelta)
    assert not isinstance(deltas[0], ToolCallRequest)
    assert "good, or is there a defect" in deltas[0].text
    assert checklist.answers == {}
    assert ctx.awaiting_answer_for == "tires"

    recorded = PolicyBackend().decide("Confirm tires, they look good", ctx)
    assert isinstance(recorded[0], ToolCallRequest)
    assert recorded[0].arguments["verdict"] == "pass"
