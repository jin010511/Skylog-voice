from __future__ import annotations

from app.store import summarize
from tests.conftest import drive_call
from tests.test_simulation import NOMINAL


def test_first_token_latency_is_recorded(client, app):
    drive_call(client, NOMINAL[:3], expect_end=False)
    session = app.state.sessions[-1]
    metrics = app.state.store.metrics()
    names = {m["name"] for m in metrics}
    assert "turn.first_token_ms" in names
    assert "turn.total_ms" in names
    assert "llm.first_token_ms" in names


def test_metrics_endpoint_reports_percentiles(client, app):
    drive_call(client, NOMINAL[:3], expect_end=False)
    body = client.get("/metrics").json()
    latency = body["latency"]
    assert latency["turn.first_token_ms"]["count"] >= 1
    assert latency["turn.first_token_ms"]["p50"] is not None


def test_offline_latency_is_fast(client, app):
    drive_call(client, NOMINAL[:2], expect_end=False)
    values = [m["value"] for m in app.state.store.metrics("turn.first_token_ms")]
    assert values
    assert max(values) < 500


def test_summarize_handles_empty():
    assert summarize([], "x") == {"count": 0, "p50": None, "p95": None, "max": None}


def test_summarize_percentiles():
    rows = [{"name": "x", "value": v} for v in (10, 20, 30, 40, 50)]
    result = summarize(rows, "x")
    assert result["count"] == 5
    assert result["p50"] == 30
    assert result["max"] == 50
