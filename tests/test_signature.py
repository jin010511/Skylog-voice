from __future__ import annotations

from app.signature import compute_signature, verify_signature, ws_signature_url

TOKEN = "1234567890abcdef1234567890abcdef"


def test_roundtrip_signature():
    signature = compute_signature(TOKEN, "https://example.test/twiml/action", {"A": "1", "B": "2"})
    assert verify_signature(TOKEN, signature, "https://example.test/twiml/action", {"A": "1", "B": "2"})


def test_parameter_order_does_not_matter():
    first = compute_signature(TOKEN, "https://example.test/x", {"A": "1", "B": "2"})
    second = compute_signature(TOKEN, "https://example.test/x", {"B": "2", "A": "1"})
    assert first == second


def test_tampered_payload_rejected():
    signature = compute_signature(TOKEN, "https://example.test/x", {"Body": "hello"})
    assert not verify_signature(TOKEN, signature, "https://example.test/x", {"Body": "goodbye"})


def test_missing_signature_rejected_when_enabled():
    assert not verify_signature(TOKEN, None, "https://example.test/x", {})


def test_validation_disabled_passes():
    assert verify_signature(None, None, "https://example.test/x", {}, enabled=False)


def test_no_token_configured_passes():
    assert verify_signature(None, None, "https://example.test/x", {})


def test_ws_signature_url_switches_scheme():
    assert ws_signature_url("https://abc.ngrok.app") == "wss://abc.ngrok.app/ws"
    assert ws_signature_url("http://localhost:8000") == "ws://localhost:8000/ws"


def test_signature_is_base64_sha1():
    signature = compute_signature(TOKEN, "https://example.test/x")
    assert len(signature) == 28
    assert signature.endswith("=")
