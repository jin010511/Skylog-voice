from __future__ import annotations

from app.agent.guardrails import (
    EMERGENCY_SCRIPT,
    SentenceChunker,
    detect_emergency,
    sanitize_claims,
    validate_readback,
)


def test_detects_smoke():
    assert detect_emergency("there is smoke in the cockpit").is_emergency


def test_detects_engine_failure():
    assert detect_emergency("I had an engine failure on downwind").is_emergency


def test_detects_injury():
    assert detect_emergency("my passenger is injured").is_emergency


def test_ignores_negated_smoke():
    assert not detect_emergency("no smoke, everything looks normal").is_emergency


def test_ignores_dont_see_smoke():
    assert not detect_emergency("I don't see any smoke").is_emergency


def test_ignores_negated_fire():
    assert not detect_emergency("without fire or smoke").is_emergency


def test_plain_checklist_answer_is_not_emergency():
    assert not detect_emergency("confirm fuel sump, no water").is_emergency


def test_trigger_is_recorded():
    verdict = detect_emergency("engine quit over the bay")
    assert verdict.trigger == "engine quit"


def test_emergency_script_names_121_5():
    assert "one two one point five" in EMERGENCY_SCRIPT


def test_readback_requires_item_and_confirmation():
    assert validate_readback("confirm documents, they are on board", "documents")
    assert not validate_readback("yes", "documents")
    assert not validate_readback("confirm", "fuel_sump")


def test_dtmf_counts_as_readback():
    assert validate_readback("[dtmf] 1 confirmed, it checks out", "control_surfaces")
    assert not validate_readback("[dtmf] 2 confirmed, it failed", "control_surfaces")


def test_sanitizes_clearance_claim():
    text, hits = sanitize_claims("You're cleared for flight. Have a good one.")
    assert "cleared for flight" not in text.lower()
    assert "only the duty mechanic" in text.lower()
    assert hits


def test_sanitizes_airworthy_claim():
    text, hits = sanitize_claims("The aircraft is airworthy now.")
    assert "is airworthy" not in text.lower()
    assert hits


def test_keeps_neutral_sentences():
    text, hits = sanitize_claims("Fuel is thirty five gallons.")
    assert hits == []
    assert text == "Fuel is thirty five gallons."


def test_sanitize_keeps_multiple_sentences_apart():
    text, _ = sanitize_claims("You are cleared. Fuel is fine.")
    assert "Fuel is fine." in text


def test_chunker_splits_on_sentence_end():
    chunker = SentenceChunker()
    assert chunker.push("Hello there. ") == ["Hello there. "]
    assert chunker.flush() == ""


def test_chunker_buffers_partial_sentences():
    chunker = SentenceChunker()
    assert chunker.push("Hello") == []
    assert chunker.push(" there. ") == ["Hello there. "]


def test_chunker_holds_sentence_without_trailing_space():
    chunker = SentenceChunker()
    assert chunker.push("Hello there.") == []
    assert chunker.flush() == "Hello there."


def test_chunker_flushes_long_text():
    chunker = SentenceChunker(max_chars=10)
    assert chunker.push("aaaa bbbb cccc dddd") != []


def test_chunker_flush_returns_remainder():
    chunker = SentenceChunker()
    chunker.push("no terminator")
    assert chunker.flush() == "no terminator"
