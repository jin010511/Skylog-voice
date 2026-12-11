from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.notify import Notifier
from app.orchestrator import AgentOrchestrator
from app.services import build_services
from app.session import CallSession
from app.store import Store
from app.tools.registry import Toolbox

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        public_base_url="https://demo.example.test",
        store_path=tmp_path / "skylog.db",
        data_dir=PROJECT_ROOT / "data",
        silence_timeout_s=30.0,
        llm_mode="offline",
    )


@pytest.fixture()
def store(settings: Settings) -> Store:
    store = Store(settings.store_path)
    yield store
    store.close()


@pytest.fixture()
def toolbox(settings: Settings, store: Store) -> Toolbox:
    services = build_services(settings)
    return Toolbox(
        store=store,
        fleet=services["fleet"],
        mel=services["mel"],
        weather=services["weather"],
        notifier=Notifier(settings, store),
    )


@pytest.fixture()
def app(settings: Settings):
    app = create_app(settings)
    return app


@pytest.fixture()
def client(app):
    with TestClient(app) as client:
        yield client


class Collector:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def __call__(self, payload: dict[str, Any]) -> None:
        self.messages.append(payload)

    @property
    def text(self) -> str:
        return " ".join(
            m.get("token", "") for m in self.messages if m.get("type") == "text"
        ).strip()

    @property
    def end(self) -> dict[str, Any] | None:
        for message in self.messages:
            if message.get("type") == "end":
                return json.loads(message.get("handoffData") or "{}")
        return None


@pytest.fixture()
def make_session(settings: Settings, store: Store, toolbox: Toolbox):
    from app.llm.policy import PolicyBackend

    def _make(backend: Any | None = None) -> tuple[CallSession, Collector]:
        backend = backend or PolicyBackend()
        orchestrator = AgentOrchestrator(settings, backend, PolicyBackend(), toolbox, store)
        collector = Collector()
        session = CallSession(settings, store, orchestrator, collector, session_id="VXTEST")
        return session, collector

    return _make


def drive_call(
    client: TestClient,
    lines: list[str],
    tail: str | None = None,
    expect_end: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Speak the caller's lines over a real WebSocket; return transcript + handoff."""
    transcript: list[dict[str, Any]] = []
    handoff: dict[str, Any] = {}
    with client.websocket_connect("/ws") as ws:
        ws.send_json(
            {
                "type": "setup",
                "sessionId": "VXWS",
                "callSid": "CAWS",
                "from": "+14155550123",
                "to": "+14155550100",
                "direction": "inbound",
                "callType": "PSTN",
                "callStatus": "RINGING",
                "customParameters": {"tail": tail} if tail else {},
            }
        )
        for line in lines:
            transcript.append({"role": "caller", "text": line})
            ws.send_json({"type": "prompt", "voicePrompt": line, "last": True})
            while True:
                message = ws.receive_json()
                if message.get("type") == "text":
                    transcript.append({"role": "agent", "text": message.get("token", ""), "last": message.get("last")})
                    if message.get("last"):
                        break
                elif message.get("type") == "end":
                    handoff = json.loads(message.get("handoffData") or "{}")
                    return transcript, handoff
        if not expect_end:
            return transcript, handoff
        while True:
            message = ws.receive_json()
            if message.get("type") == "end":
                handoff = json.loads(message.get("handoffData") or "{}")
                break
    return transcript, handoff
