from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.signature import compute_signature


def test_healthz(client):
    body = client.get("/healthz").json()
    assert body["ok"] is True
    assert body["backend"] == "policy"


def test_inbound_twiml_get(client):
    response = client.get("/twiml/inbound")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert "ConversationRelay" in response.text


def test_inbound_twiml_post_with_tail(client):
    response = client.post("/twiml/inbound", data={"tail": "N123AB"})
    assert 'value="N123AB"' in response.text


def test_outbound_twiml(client):
    response = client.get("/twiml/outbound?tail=N456CD")
    assert response.status_code == 200
    assert "ConversationRelay" in response.text


def test_action_transfers_to_duty(client):
    handoff = {"reason": "emergency", "transfer": True}
    response = client.post("/twiml/action", data={"HandoffData": json.dumps(handoff)})
    assert response.status_code == 200
    assert "<Dial" in response.text


def test_action_saves_and_hangs_up(client):
    handoff = {"reason": "checklist_complete", "transfer": False, "closing": "Log saved."}
    response = client.post("/twiml/action", data={"HandoffData": json.dumps(handoff)})
    assert "<Dial" not in response.text
    assert "Log saved." in response.text


def test_action_without_handoff_is_graceful(client):
    response = client.post("/twiml/action", data={})
    assert response.status_code == 200
    assert "Fly safe" in response.text


def test_action_rejects_bad_signature():
    settings = Settings(
        public_base_url="https://demo.example.test",
        store_path=":memory:",
        validate_signatures=True,
        twilio_auth_token="secret-token",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/twiml/action",
            data={"HandoffData": "{}"},
            headers={"X-Twilio-Signature": "bogus"},
        )
    assert response.status_code == 403


def test_action_accepts_valid_signature():
    settings = Settings(
        public_base_url="https://demo.example.test",
        store_path=":memory:",
        validate_signatures=True,
        twilio_auth_token="secret-token",
    )
    form = {"HandoffData": json.dumps({"reason": "checklist_complete"})}
    signature = compute_signature("secret-token", settings.action_url, form)
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/twiml/action", data=form, headers={"X-Twilio-Signature": signature}
        )
    assert response.status_code == 200


def test_status_callback(client):
    assert client.post("/twiml/status", data={"CallStatus": "completed"}).status_code == 204


def test_trigger_requires_e164(client):
    response = client.post("/call", json={"to": "010-1234-5678"})
    assert response.status_code == 400


def test_trigger_is_dry_run_without_credentials(client):
    response = client.post("/call", json={"to": "+14155550100", "tail": "N123AB"})
    body = response.json()
    assert body["status"] == "dry_run"
    assert body["twiml_url"].endswith("/twiml/outbound?tail=N123AB")


def test_metrics_endpoint_shape(client):
    body = client.get("/metrics").json()
    assert "turns" in body
    assert "interrupts" in body
    assert isinstance(body["latency"], dict)


def test_landing_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "SkyLog" in response.text
