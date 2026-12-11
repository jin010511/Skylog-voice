from __future__ import annotations

import asyncio
import json

from app.config import Settings
from app.llm.base import TextDelta
from app.orchestrator import AgentOrchestrator
from app.llm.policy import PolicyBackend
from app.session import CallSession


class SlowBackend:
    name = "slow"

    async def astream(self, messages, tools, *, ctx=None):
        for index in range(30):
            await asyncio.sleep(0.02)
            yield TextDelta(f"word{index} ")


def build(settings, store, toolbox, backend=None, session_id="VXSESS", sink=None):
    from tests.conftest import Collector

    collector = sink or Collector()
    orch = AgentOrchestrator(settings, backend or PolicyBackend(), PolicyBackend(), toolbox, store)
    session = CallSession(settings, store, orch, collector, session_id=session_id)
    return session, collector


SETUP = {
    "type": "setup",
    "sessionId": "VXFROMTWILIO",
    "callSid": "CASESS",
    "from": "+14155550123",
    "to": "+14155550100",
    "direction": "inbound",
    "callType": "PSTN",
    "callStatus": "RINGING",
    "customParameters": {},
}


def prompt(text: str) -> dict:
    return {"type": "prompt", "voicePrompt": text, "last": True}


def test_setup_creates_call(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        return session

    session = asyncio.run(scenario())
    row = store.get_call(session.session_id)
    assert row["call_sid"] == "CASESS"
    assert row["direction"] == "inbound"


def test_setup_reads_tail_parameter(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        message = dict(SETUP, customParameters={"tail": "N123AB"})
        await session.handle_message(message)
        return session

    session = asyncio.run(scenario())
    assert session.tail_candidate == "N123AB"


def test_prompt_speaks_and_closes_talk_cycle(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message(prompt("I need a preflight"))
        await session.wait_idle()
        return collector

    collector = asyncio.run(scenario())
    assert "tail number" in collector.text
    text_messages = [m for m in collector.messages if m["type"] == "text"]
    assert text_messages[-1]["last"] is True


def test_partial_prompt_is_ignored(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message({"type": "prompt", "voicePrompt": "half a sen", "last": False})
        await session.wait_idle()
        return collector

    collector = asyncio.run(scenario())
    assert collector.messages == []


def test_dtmf_is_mapped_to_text(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message({"type": "dtmf", "digit": "1"})
        await session.wait_idle()
        return session, collector

    session, collector = asyncio.run(scenario())
    assert store.metrics("ws.dtmf")
    assert collector.text


def test_interrupt_cancels_agent_speech(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox, backend=SlowBackend())
        await session.handle_message(SETUP)
        await session.handle_message(prompt("start talking"))
        await asyncio.sleep(0.05)
        session.on_interrupt({"utteranceUntilInterrupt": "SkyLog"})
        await asyncio.sleep(0.02)
        return session, collector

    session, collector = asyncio.run(scenario())
    assert store.metrics("ws.interrupt")
    assert len([m for m in collector.messages if m["type"] == "text"]) < 30


def test_silence_nudges_then_hangs_up(settings: Settings, store, toolbox):
    fast = settings.with_overrides(silence_timeout_s=0.02, silence_max_prompts=1)

    async def scenario():
        session, collector = build(fast, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message(prompt("N123AB preflight"))
        await session.wait_idle()
        await asyncio.sleep(0.08)
        return collector

    collector = asyncio.run(scenario())
    assert "Are you still there?" in collector.text
    assert collector.end is not None
    assert collector.end["reason"] == "no_response"


def test_reconnect_replays_last_question(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message(prompt("hello"))
        await session.wait_idle()
        before = len(collector.messages)
        await session.handle_message(dict(SETUP, connectionType="reconnect", reconnectAttempt=1))
        return collector, before

    collector, before = asyncio.run(scenario())
    assert len(collector.messages) > before
    assert store.metrics("ws.reconnect")


def test_twilio_error_is_logged(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message({"type": "error", "description": "64107 bad message"})
        return session

    session = asyncio.run(scenario())
    assert store.metrics("ws.twilio_error")
    turns = store.list_turns(session.session_id)
    assert any(t["role"] == "system" and "64107" in (t["meta"] or "") for t in turns)


def test_unknown_message_type_counted(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_message({"type": "mystery"})
        return session

    session = asyncio.run(scenario())
    assert store.metrics("ws.unknown_type")


def test_bad_json_does_not_crash(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.handle_raw("{not json")

    asyncio.run(scenario())
    assert store.metrics("ws.bad_json")


def test_finish_sends_end_and_closes_call(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.finish({"reason": "checklist_complete", "tail": "N123AB"})
        return session, collector

    session, collector = asyncio.run(scenario())
    assert collector.end["reason"] == "checklist_complete"
    assert session.ended is True
    assert store.get_call(session.session_id)["outcome"] == "checklist_complete"


def test_finish_is_idempotent(settings: Settings, store, toolbox):
    async def scenario():
        session, collector = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.finish({"reason": "a"})
        await session.finish({"reason": "b"})
        return collector

    collector = asyncio.run(scenario())
    assert len([m for m in collector.messages if m["type"] == "end"]) == 1


def test_disconnect_closes_open_call(settings: Settings, store, toolbox):
    async def scenario():
        session, _ = build(settings, store, toolbox)
        await session.handle_message(SETUP)
        await session.on_disconnect()
        return session

    session = asyncio.run(scenario())
    assert store.get_call(session.session_id)["outcome"] == "disconnected"
