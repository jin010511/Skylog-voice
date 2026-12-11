from __future__ import annotations

from pathlib import Path

import pytest

from app.agent.checklist import build_checklist

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture()
def checklist():
    return build_checklist("preflight", DATA)


def test_starts_at_first_item(checklist):
    assert checklist.current.id == "documents"
    assert checklist.progress == "0/8"


def test_answer_advances(checklist):
    result = checklist.answer("documents", "pass")
    assert result["completed"] is False
    assert result["next_item"]["id"] == "fuel_sump"
    assert checklist.progress == "1/8"


def test_out_of_order_answer_rejected(checklist):
    with pytest.raises(ValueError):
        checklist.answer("fuel_sump", "pass")


def test_unknown_verdict_rejected(checklist):
    with pytest.raises(ValueError):
        checklist.answer("documents", "maybe")


def test_critical_failure_blocks_and_stops(checklist):
    result = checklist.answer("documents", "fail")
    assert result["blocked"] is True
    assert result["completed"] is True
    assert checklist.current is None
    assert checklist.failed_items()[0]["verdict"] == "fail"


def test_standard_failure_continues(checklist):
    checklist.answer("documents", "pass")
    checklist.answer("fuel_sump", "pass")
    checklist.answer("fuel_quantity", "pass")
    checklist.answer("oil", "pass")
    checklist.answer("control_surfaces", "pass")
    result = checklist.answer("lights", "fail")
    assert result["blocked"] is False
    assert result["completed"] is False
    assert result["requires_discrepancy"] is True
    assert result["next_item"]["id"] == "tires"


def test_unable_on_critical_blocks(checklist):
    result = checklist.answer("documents", "unable")
    assert result["blocked"] is True


def test_na_does_not_block(checklist):
    result = checklist.answer("documents", "na")
    assert result["blocked"] is False


def test_completing_all_items(checklist):
    for item in list(checklist.items):
        checklist.answer(item.id, "pass")
    assert checklist.completed is True
    assert checklist.blocked is False
    assert checklist.failed_items() == []
    assert checklist.summary()["progress"] == "8/8"


def test_unknown_checklist_kind():
    with pytest.raises(KeyError):
        build_checklist("postflight", DATA)


def test_state_serialises(checklist):
    checklist.answer("documents", "pass")
    assert '"index": 1' in checklist.to_json()
