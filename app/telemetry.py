"""Latency and turn instrumentation.

Judges score real-time behaviour, so every stage (first token, full reply,
tool call, LLM round) is measured and exported. The numbers in the demo video
come from this module, not from estimates.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from .store import Store


class Telemetry:
    def __init__(self, store: Store, session_id: str | None = None):
        self.store = store
        self.session_id = session_id

    def record(self, name: str, value_ms: float) -> None:
        self.store.record_metric(self.session_id, name, round(value_ms, 2))

    @contextmanager
    def timer(self, name: str) -> Iterator[dict[str, float]]:
        box = {"start": time.perf_counter()}
        try:
            yield box
        finally:
            box["elapsed_ms"] = (time.perf_counter() - box["start"]) * 1000
            self.record(name, box["elapsed_ms"])


class Stopwatch:
    """Monotonic stopwatch with an injectable clock for deterministic tests."""

    def __init__(self, clock=time.perf_counter):
        self._clock = clock
        self._start = clock()

    def reset(self) -> None:
        self._start = self._clock()

    @property
    def elapsed_ms(self) -> float:
        return (self._clock() - self._start) * 1000
