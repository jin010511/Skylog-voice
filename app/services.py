"""Local aviation data services used by the voice agent's tools.

Everything here is fixture-backed so the project runs without a key, a
database server, or an external aviation API. The interfaces are the same ones
a production deployment would call.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import Settings


class FleetService:
    def __init__(self, data_dir: Path):
        with open(Path(data_dir) / "fleet.json", encoding="utf-8") as fh:
            self._fleet: dict[str, dict[str, Any]] = json.load(fh)

    def normalize_tail(self, tail: str) -> str:
        compact = re.sub(r"[^A-Za-z0-9]", "", tail or "").upper()
        if compact and not compact.startswith("N"):
            compact = "N" + compact
        return compact

    def lookup(self, tail: str) -> dict[str, Any] | None:
        key = self.normalize_tail(tail)
        aircraft = self._fleet.get(key)
        if not aircraft:
            return None
        payload = json.loads(json.dumps(aircraft))  # defensive copy
        payload["tail"] = key
        payload["dispatch_blockers"] = self._blockers(payload)
        payload["released_for_service"] = not payload["dispatch_blockers"]
        return payload

    def _blockers(self, aircraft: dict[str, Any]) -> list[str]:
        blockers: list[str] = []
        if aircraft["airworthiness"]["status"] != "airworthy":
            blockers.append(f"airworthiness status is {aircraft['airworthiness']['status']}")
        for disc in aircraft.get("open_discrepancies", []):
            if disc.get("severity") == "grounding" and disc.get("status") == "open":
                blockers.append(f"open grounding discrepancy {disc['id']}: {disc['title']}")
        fuel = aircraft.get("fuel", {})
        total = fuel.get("left_gal", 0) + fuel.get("right_gal", 0)
        if fuel and total < fuel.get("minimum_required_gal", 0):
            blockers.append(
                f"fuel on board {total:.1f} gal is below the {fuel['minimum_required_gal']:.0f} gal minimum"
            )
        return blockers

    def knowntails(self) -> list[str]:
        return sorted(self._fleet)


class MelService:
    def __init__(self, data_dir: Path):
        with open(Path(data_dir) / "mel.json", encoding="utf-8") as fh:
            self._entries: list[dict[str, Any]] = json.load(fh)

    def search(self, query: str, limit: int = 2) -> list[dict[str, Any]]:
        q = (query or "").lower()
        scored: list[tuple[int, dict[str, Any]]] = []
        for entry in self._entries:
            score = 0
            for kw in entry.get("keywords", []):
                if kw in q:
                    score += 3 if " " in kw else 2
            for word in q.split():
                if len(word) > 3 and word in entry["item"].lower():
                    score += 1
            if entry["ref"].lower() in q or entry["ata"][:5] in q:
                score += 4
            if score:
                scored.append((score, entry))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [dict(entry) for _, entry in scored[:limit]]

    def get(self, ref: str) -> dict[str, Any] | None:
        for entry in self._entries:
            if entry["ref"].lower() == ref.lower():
                return dict(entry)
        return None


class WeatherService:
    def __init__(self, data_dir: Path):
        with open(Path(data_dir) / "weather.json", encoding="utf-8") as fh:
            self._stations: dict[str, dict[str, Any]] = json.load(fh)

    def brief(self, station: str) -> dict[str, Any] | None:
        key = (station or "").upper().strip()
        if key.startswith("K") and key not in self._stations:
            key = key[1:]
        entry = self._stations.get(key)
        if not entry:
            entry = self._stations.get("K" + key)
        return dict(entry) if entry else None


def build_services(settings: Settings) -> dict[str, Any]:
    return {
        "fleet": FleetService(settings.data_dir),
        "mel": MelService(settings.data_dir),
        "weather": WeatherService(settings.data_dir),
    }
