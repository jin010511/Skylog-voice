"""SQLite persistence: calls, turns, discrepancy drafts, SMS records, metrics.

The database is intentionally small and dependency-free. It gives the demo a
real audit trail (which matters for aviation) and lets the operator export a
maintenance write-up after a call.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    session_id TEXT PRIMARY KEY,
    call_sid TEXT,
    tail TEXT,
    direction TEXT,
    started_at REAL NOT NULL,
    ended_at REAL,
    outcome TEXT,
    handoff TEXT
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    meta TEXT
);
CREATE TABLE IF NOT EXISTS discrepancies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    tail TEXT NOT NULL,
    ata TEXT,
    title TEXT NOT NULL,
    description TEXT,
    severity TEXT NOT NULL DEFAULT 'normal',
    mel_ref TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    to_number TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,
    provider_sid TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id);
CREATE INDEX IF NOT EXISTS idx_disc_session ON discrepancies(session_id);
CREATE INDEX IF NOT EXISTS idx_metrics_name ON metrics(name);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # -- calls ----------------------------------------------------------
    def create_call(
        self,
        session_id: str,
        call_sid: str = "",
        tail: str | None = None,
        direction: str = "inbound",
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO calls(session_id, call_sid, tail, direction, started_at)"
                " VALUES (?,?,?,?,?)",
                (session_id, call_sid, tail, direction, time.time()),
            )
            self._conn.commit()

    def update_call(self, session_id: str, **fields: Any) -> None:
        if not fields:
            return
        columns = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._conn.execute(
                f"UPDATE calls SET {columns} WHERE session_id=?",
                (*fields.values(), session_id),
            )
            self._conn.commit()

    def end_call(self, session_id: str, outcome: str, handoff: dict[str, Any] | None = None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE calls SET ended_at=?, outcome=?, handoff=? WHERE session_id=?",
                (time.time(), outcome, json.dumps(handoff or {}), session_id),
            )
            self._conn.commit()

    def get_call(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM calls WHERE session_id=?", (session_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_calls(self, limit: int = 8) -> list[dict[str, Any]]:
        """Most recent calls first, with the counts the landing page shows."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.*, "
                " (SELECT COUNT(*) FROM discrepancies d WHERE d.session_id=c.session_id) AS discrepancies,"
                " (SELECT COUNT(*) FROM notifications n WHERE n.session_id=c.session_id) AS notifications,"
                " (SELECT COUNT(*) FROM turns t WHERE t.session_id=c.session_id AND t.role='caller') AS answers"
                " FROM calls c ORDER BY c.started_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    # -- turns ----------------------------------------------------------
    def add_turn(
        self, session_id: str, role: str, text: str, meta: dict[str, Any] | None = None
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO turns(session_id, role, text, created_at, meta) VALUES (?,?,?,?,?)",
                (session_id, role, text, time.time(), json.dumps(meta or {})),
            )
            self._conn.commit()

    def list_turns(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM turns WHERE session_id=? ORDER BY id", (session_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- discrepancies --------------------------------------------------
    def add_discrepancy(
        self,
        session_id: str,
        tail: str,
        title: str,
        description: str = "",
        severity: str = "normal",
        ata: str | None = None,
        mel_ref: str | None = None,
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO discrepancies(session_id, tail, ata, title, description, severity, mel_ref, created_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (session_id, tail, ata, title, description, severity, mel_ref, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_discrepancies(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM discrepancies WHERE session_id=? ORDER BY id", (session_id,)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM discrepancies ORDER BY id"
                ).fetchall()
        return [dict(r) for r in rows]

    # -- notifications ---------------------------------------------------
    def add_notification(
        self,
        session_id: str,
        to_number: str,
        body: str,
        status: str,
        provider_sid: str | None = None,
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO notifications(session_id, to_number, body, status, provider_sid, created_at)"
                " VALUES (?,?,?,?,?,?)",
                (session_id, to_number, body, status, provider_sid, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_notifications(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM notifications WHERE session_id=? ORDER BY id", (session_id,)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM notifications ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    # -- metrics ---------------------------------------------------------
    def record_metric(self, session_id: str | None, name: str, value: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO metrics(session_id, name, value, created_at) VALUES (?,?,?,?)",
                (session_id, name, float(value), time.time()),
            )
            self._conn.commit()

    def metrics(self, name: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if name:
                rows = self._conn.execute(
                    "SELECT * FROM metrics WHERE name=? ORDER BY id", (name,)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM metrics ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def summarize(rows: Iterable[dict[str, Any]], name: str) -> dict[str, Any]:
    values = sorted(float(r["value"]) for r in rows if r["name"] == name)
    if not values:
        return {"count": 0, "p50": None, "p95": None, "max": None}
    def pct(p: float) -> float:
        idx = min(len(values) - 1, max(0, int(round((len(values) - 1) * p))))
        return round(values[idx], 2)

    return {"count": len(values), "p50": pct(0.5), "p95": pct(0.95), "max": round(values[-1], 2)}
