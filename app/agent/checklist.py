"""Checklist state machine with aviation-safety criticality rules."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VERDICTS = {"pass", "fail", "na", "unable"}


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    section: str
    prompt: str
    criticality: str = "standard"
    readback: bool = False
    ata: str = ""

    @property
    def critical(self) -> bool:
        return self.criticality == "critical"


@dataclass
class Checklist:
    kind: str
    name: str
    items: list[ChecklistItem]
    index: int = 0
    answers: dict[str, dict[str, Any]] = field(default_factory=dict)
    blocked: bool = False
    completed: bool = False

    @property
    def current(self) -> ChecklistItem | None:
        if self.completed or self.index >= len(self.items):
            return None
        return self.items[self.index]

    @property
    def progress(self) -> str:
        return f"{min(self.index, len(self.items))}/{len(self.items)}"

    def answer(self, item_id: str, verdict: str, note: str = "") -> dict[str, Any]:
        verdict = verdict.lower().strip()
        if verdict not in VERDICTS:
            raise ValueError(f"unknown verdict: {verdict}")
        current = self.current
        if current is None:
            raise ValueError("checklist already complete")
        if item_id != current.id:
            raise ValueError(f"out of order: expected {current.id}, got {item_id}")

        self.answers[item_id] = {
            "verdict": verdict,
            "note": note,
            "criticality": current.criticality,
            "ata": current.ata,
        }
        requires_discrepancy = verdict in {"fail", "unable"}
        if current.critical and verdict in {"fail", "unable"}:
            self.blocked = True
            self.completed = True
        else:
            self.index += 1
            if self.index >= len(self.items):
                self.completed = True

        nxt = self.current
        return {
            "item_id": item_id,
            "verdict": verdict,
            "requires_discrepancy": requires_discrepancy,
            "blocked": self.blocked,
            "completed": self.completed,
            "next_item": _item_payload(nxt) if nxt else None,
            "progress": self.progress,
        }

    def failed_items(self) -> list[dict[str, Any]]:
        return [
            {"item_id": k, **v}
            for k, v in self.answers.items()
            if v["verdict"] in {"fail", "unable"}
        ]

    def summary(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "name": self.name,
            "progress": self.progress,
            "blocked": self.blocked,
            "completed": self.completed,
            "failed": self.failed_items(),
            "answers": self.answers,
        }

    def to_json(self) -> str:
        return json.dumps(
            {
                "kind": self.kind,
                "name": self.name,
                "index": self.index,
                "answers": self.answers,
                "blocked": self.blocked,
                "completed": self.completed,
            }
        )


def _item_payload(item: ChecklistItem | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {
        "id": item.id,
        "section": item.section,
        "prompt": item.prompt,
        "criticality": item.criticality,
        "readback": item.readback,
        "ata": item.ata,
    }


def load_checklists(data_dir: Path) -> dict[str, dict[str, Any]]:
    with open(Path(data_dir) / "checklists.json", encoding="utf-8") as fh:
        return json.load(fh)


def build_checklist(kind: str, data_dir: Path) -> Checklist:
    catalog = load_checklists(data_dir)
    if kind not in catalog:
        raise KeyError(f"unknown checklist: {kind}")
    entry = catalog[kind]
    return Checklist(
        kind=kind,
        name=entry["name"],
        items=[ChecklistItem(**item) for item in entry["items"]],
    )
