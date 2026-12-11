from __future__ import annotations

import asyncio

import pytest

from app.llm.base import TextDelta, ToolCallRequest
from app.orchestrator import AgentOrchestrator, EndEvent, NoticeEvent, TokenEvent, ToolEvent


class ScriptedBackend:
    """Plays back a list of delta lists, one list per model round."""

    name = "scripted"

    def __init__(self, rounds):
        self.rounds = list(rounds)
        self.calls = 0

    async def astream(self, messages, tools, *, ctx=None):
        self.calls += 1
        deltas = self.rounds.pop(0) if self.rounds else [TextDelta("Understood.")]
        for delta in deltas:
            yield delta


class FailingBackend:
    name = "failing"

    async def astream(self, messages, tools, *, ctx=None):
        raise RuntimeError("provider exploded")
        yield TextDelta("never")


def collect_events(orch, session, text):
    async def run():
        return [event async for event in orch.respond(session, text)]

    return asyncio.run(run())


def test_streams_text_tokens(make_session):
    session, collector = make_session(ScriptedBackend([[TextDelta("Hello. "), TextDelta("Ready? ")]]))
    events = collect_events(session.orchestrator, session, "hi")
    tokens = [e.text for e in events if isinstance(e, TokenEvent)]
    assert tokens
    assert "Hello." in collector.text or "Hello." in " ".join(tokens)


def test_runs_tool_then_answers(make_session):
    backend = ScriptedBackend(
        [
            [ToolCallRequest("lookup_aircraft", {"tail": "N123AB"}, id="c1")],
            [TextDelta("That is a Cessna 172S.")],
        ]
    )
    session, _ = make_session(backend)
    events = collect_events(session.orchestrator, session, "N123AB")
    tools = [e for e in events if isinstance(e, ToolEvent)]
    assert tools and tools[0].name == "lookup_aircraft"
    assert session.tail == "N123AB"
    assert any(isinstance(e, TokenEvent) for e in events)


def test_backend_failure_falls_back_to_policy(make_session):
    session, _ = make_session(FailingBackend())
    events = collect_events(session.orchestrator, session, "I need a preflight")
    text = " ".join(e.text for e in events if isinstance(e, TokenEvent))
    assert any(isinstance(e, NoticeEvent) and e.kind == "llm_failover" for e in events)
    assert "tail number" in text


def test_emergency_short_circuits_backend(make_session):
    backend = ScriptedBackend([[TextDelta("should not run")]])
    session, _ = make_session(backend)
    events = collect_events(session.orchestrator, session, "there is smoke in the cockpit")
    text = " ".join(e.text for e in events if isinstance(e, TokenEvent))
    assert backend.calls == 0
    assert "one two one point five" in text
    assert any(isinstance(e, EndEvent) for e in events)
    assert session.escalated is True
    assert any(
        n["status"] == "dry_run" for n in session.store.list_notifications(session.session_id)
    )


def test_blocks_clearance_language(make_session):
    session, collector = make_session(
        ScriptedBackend([[TextDelta("You're cleared for flight. Enjoy. ")]])
    )
    collect_events(session.orchestrator, session, "are we good?")
    assert "cleared for flight" not in collector.text.lower()
    assert session.store.metrics("guardrail.claim_blocked")


def test_end_call_tool_produces_end_event(make_session):
    backend = ScriptedBackend(
        [
            [ToolCallRequest("end_call", {"closing": "Fly safe."}, id="c1")],
            [TextDelta("Fly safe.")],
        ]
    )
    session, _ = make_session(backend)
    events = collect_events(session.orchestrator, session, "that's all")
    assert any(isinstance(e, EndEvent) for e in events)
    assert session.ready_to_end is True


def test_tool_rounds_are_capped(make_session):
    rounds = [
        [ToolCallRequest("get_weather_brief", {"station": "KPAO"}, id=f"c{i}")]
        for i in range(12)
    ]
    session, _ = make_session(ScriptedBackend(rounds))
    events = collect_events(session.orchestrator, session, "weather please")
    assert any(isinstance(e, NoticeEvent) and e.kind == "max_rounds" for e in events)


def test_history_keeps_user_and_assistant_turns(make_session):
    session, _ = make_session(ScriptedBackend([[TextDelta("Standing by. ")]]))
    collect_events(session.orchestrator, session, "hello")
    roles = [m["role"] for m in session.history]
    assert roles[0] == "user"
    assert "assistant" in roles
