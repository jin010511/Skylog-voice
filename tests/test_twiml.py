from __future__ import annotations

import xml.etree.ElementTree as ET

from app.config import Settings
from app.twiml import action_twiml, error_twiml, inbound_twiml, outbound_twiml, parse_handoff


def _root(xml: str):
    return ET.fromstring(xml)


def test_inbound_returns_valid_xml(settings: Settings):
    root = _root(inbound_twiml(settings))
    assert root.tag == "Response"
    connect = root.find("Connect")
    assert connect is not None
    assert connect.get("action") == "https://demo.example.test/twiml/action"


def test_inbound_uses_secure_websocket_url(settings: Settings):
    relay = _root(inbound_twiml(settings)).find("Connect/ConversationRelay")
    assert relay is not None
    assert relay.get("url") == "wss://demo.example.test/ws"


def test_inbound_voice_settings(settings: Settings):
    relay = _root(inbound_twiml(settings)).find("Connect/ConversationRelay")
    assert relay is not None
    assert relay.get("dtmfDetection") == "true"
    assert relay.get("interruptible") == "any"
    assert relay.get("applicationReconnect") == "true"
    assert relay.get("transcriptionProvider") == settings.transcription_provider
    assert "MEL" in (relay.get("hints") or "")


def test_inbound_welcome_asks_for_tail(settings: Settings):
    relay = _root(inbound_twiml(settings)).find("Connect/ConversationRelay")
    assert "tail number" in relay.get("welcomeGreeting")


def test_inbound_passes_tail_parameter(settings: Settings):
    relay = _root(inbound_twiml(settings, tail="N123AB")).find("Connect/ConversationRelay")
    parameter = relay.find("Parameter")
    assert parameter.get("name") == "tail"
    assert parameter.get("value") == "N123AB"


def test_outbound_twiml_has_relay(settings: Settings):
    relay = _root(outbound_twiml(settings, to="+14155550100", tail="N456CD")).find(
        "Connect/ConversationRelay"
    )
    assert relay.find("Parameter").get("value") == "N456CD"


def test_action_transfers_for_emergency(settings: Settings):
    root = _root(action_twiml(settings, {"reason": "emergency"}))
    dial = root.find("Dial")
    assert dial is not None
    assert dial.text.strip() == settings.duty_phone
    assert dial.get("timeout") == "30"


def test_action_closes_without_transfer(settings: Settings):
    root = _root(action_twiml(settings, {"reason": "checklist_complete", "closing": "Log saved."}))
    assert root.find("Dial") is None
    assert "Log saved." in "".join(root.itertext())
    assert root.find("Hangup") is not None


def test_action_escapes_caller_text(settings: Settings):
    xml = action_twiml(settings, {"closing": "Note <script> & done"})
    assert "&lt;script&gt;" in xml
    _root(xml)  # still well-formed


def test_parse_handoff_handles_json_and_plain_text():
    assert parse_handoff('{"reason": "emergency"}')["reason"] == "emergency"
    assert parse_handoff("saved")["summary"] == "saved"
    assert parse_handoff(None) == {}


def test_error_twiml_is_speakable():
    root = _root(error_twiml("Try again later."))
    assert root.find("Say") is not None
    assert root.find("Hangup") is not None
