from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.store import Store
from app.tools.registry import Toolbox


@dataclass
class Ctx:
    settings: Any = None
    session_id: str = "VXTOOL"
    tail: str | None = None
    aircraft: dict[str, Any] | None = None
    checklist: Any = None
    discrepancy_ids: list[int] = field(default_factory=list)
    grounded: bool = False
    sms_sent: int = 0
    escalated: bool = False
    escalation_reason: str | None = None
    ready_to_end: bool = False


@pytest.fixture()
def ctx(settings: Settings, store: Store) -> Ctx:
    context = Ctx(settings=settings)
    store.create_call(context.session_id, "CATOOL")
    return context


def run(coro):
    return asyncio.run(coro)


def test_aircraft_lookup_sets_tail(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_aircraft", {"tail": "n123ab"}, ctx))
    assert result.ok
    assert result.data["found"] is True
    assert result.data["aircraft"]["type"].startswith("Cessna 172")
    assert ctx.tail == "N123AB"
    assert store.get_call(ctx.session_id)["tail"] == "N123AB"


def test_aircraft_lookup_flags_grounded_aircraft(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_aircraft", {"tail": "N456CD"}, ctx))
    aircraft = result.data["aircraft"]
    assert aircraft["released_for_service"] is False
    assert any("pitot heat" in b.lower() for b in aircraft["dispatch_blockers"])


def test_unknown_tail_lists_fleet(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_aircraft", {"tail": "N999ZZ"}, ctx))
    assert result.ok
    assert result.data["found"] is False
    assert "N123AB" in result.data["known_tails"]
    assert ctx.tail is None


def test_lookup_aircraft_requires_tail(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_aircraft", {}, ctx))
    assert not result.ok
    assert "tail number" in result.error


def test_mel_search_finds_landing_light(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_mel", {"query": "the landing light is out"}, ctx))
    assert result.data["found"] is True
    entry = result.data["matches"][0]
    assert entry["ref"] == "MEL-33-41"
    assert "Day VFR" in entry["dispatch_condition"]
    assert ctx.mel_ref == "MEL-33-41"


def test_mel_search_no_match(settings, store, toolbox, ctx):
    result = run(toolbox.call("lookup_mel", {"query": "galley coffee maker"}, ctx))
    assert result.data["found"] is False


def test_start_checklist_returns_first_item(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    result = run(toolbox.call("start_checklist", {"kind": "preflight"}, ctx))
    assert result.ok
    assert result.data["first_item"]["id"] == "documents"
    assert ctx.checklist is not None


def test_record_requires_readback_on_critical_item(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    run(toolbox.call("start_checklist", {}, ctx))
    result = run(
        toolbox.call(
            "record_checklist_item",
            {"item_id": "documents", "verdict": "pass", "caller_said": "yes"},
            ctx,
        )
    )
    assert result.data["status"] == "readback_required"
    assert ctx.checklist.progress == "0/8"


def test_record_accepts_explicit_readback(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    run(toolbox.call("start_checklist", {}, ctx))
    result = run(
        toolbox.call(
            "record_checklist_item",
            {
                "item_id": "documents",
                "verdict": "pass",
                "caller_said": "confirm documents, they are all on board",
            },
            ctx,
        )
    )
    assert result.data["status"] == "recorded"
    assert ctx.checklist.progress == "1/8"


def test_record_standard_item_needs_no_readback(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    run(toolbox.call("start_checklist", {}, ctx))
    for item in ["documents", "fuel_sump", "fuel_quantity"]:
        run(
            toolbox.call(
                "record_checklist_item",
                {"item_id": item, "verdict": "pass", "caller_said": f"confirm {item}"},
                ctx,
            )
        )
    result = run(
        toolbox.call(
            "record_checklist_item",
            {"item_id": "oil", "verdict": "pass", "caller_said": "seven quarts"},
            ctx,
        )
    )
    assert result.data["status"] == "recorded"


def test_record_without_checklist_fails(settings, store, toolbox, ctx):
    result = run(
        toolbox.call(
            "record_checklist_item",
            {"item_id": "documents", "verdict": "pass", "caller_said": "yes"},
            ctx,
        )
    )
    assert not result.ok


def test_discrepancy_requires_tail(settings, store, toolbox, ctx):
    result = run(toolbox.call("create_discrepancy", {"title": "Landing light out"}, ctx))
    assert not result.ok


def test_discrepancy_requires_mel_acknowledgement(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    result = run(
        toolbox.call(
            "create_discrepancy",
            {"title": "Landing light out", "mel_ref": "MEL-33-41"},
            ctx,
        )
    )
    assert result.data["status"] == "readback_required"
    assert "Day VFR" in result.data["dispatch_condition"]
    assert store.list_discrepancies(ctx.session_id) == []


def test_discrepancy_saved_with_acknowledgement(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    result = run(
        toolbox.call(
            "create_discrepancy",
            {
                "title": "Landing light out",
                "mel_ref": "MEL-33-41",
                "acknowledged_condition": True,
                "severity": "normal",
                "ata": "33-41-00",
            },
            ctx,
        )
    )
    assert result.data["status"] == "draft_saved"
    rows = store.list_discrepancies(ctx.session_id)
    assert len(rows) == 1
    assert rows[0]["mel_ref"] == "MEL-33-41"
    assert rows[0]["tail"] == "N123AB"


def test_grounding_discrepancy_sets_flag(settings, store, toolbox, ctx):
    run(toolbox.call("lookup_aircraft", {"tail": "N123AB"}, ctx))
    run(
        toolbox.call(
            "create_discrepancy",
            {"title": "Fuel leak", "severity": "grounding"},
            ctx,
        )
    )
    assert ctx.grounded is True


def test_sms_dry_run_is_recorded(settings, store, toolbox, ctx):
    result = run(toolbox.call("send_ops_sms", {"message": "D-1 filed"}, ctx))
    assert result.data["status"] == "dry_run"
    rows = store.list_notifications(ctx.session_id)
    assert rows[0]["body"] == "D-1 filed"
    assert rows[0]["status"] == "dry_run"


def test_sms_requires_message(settings, store, toolbox, ctx):
    assert not run(toolbox.call("send_ops_sms", {}, ctx)).ok


def test_weather_brief(settings, store, toolbox, ctx):
    result = run(toolbox.call("get_weather_brief", {"station": "KPAO"}, ctx))
    assert result.data["found"] is True
    assert "Wind calm" in result.data["brief"]["summary"]


def test_weather_unknown_station(settings, store, toolbox, ctx):
    result = run(toolbox.call("get_weather_brief", {"station": "KZZZ"}, ctx))
    assert result.data["found"] is False


def test_escalation_sets_transfer(settings, store, toolbox, ctx):
    result = run(toolbox.call("escalate_to_duty", {"reason": "emergency"}, ctx))
    assert result.data["transfer"] is True
    assert ctx.escalated is True
    assert ctx.escalation_reason == "emergency"


def test_end_call_closes_session(settings, store, toolbox, ctx):
    result = run(toolbox.call("end_call", {"closing": "Fly safe."}, ctx))
    assert result.data["status"] == "closing"
    assert ctx.ready_to_end is True


def test_unknown_tool_fails_softly(settings, store, toolbox, ctx):
    result = run(toolbox.call("launch_missiles", {}, ctx))
    assert not result.ok
    assert "unknown tool" in result.error


def test_tool_exception_is_captured(settings, store, toolbox, ctx):
    result = run(toolbox.call("record_checklist_item", {"item_id": "nope"}, ctx))
    assert not result.ok
