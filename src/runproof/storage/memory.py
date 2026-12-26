from __future__ import annotations

import threading
from collections import deque

from ..domain.records import RunRecord


class MemorySink:
    """Bounded in-memory sink for tests. The oldest runs are discarded once ``max_runs`` is reached."""

    def __init__(self, max_runs: int = 10_000) -> None:
        self._runs: deque[RunRecord] = deque(maxlen=max_runs)
        self._lock = threading.Lock()
        self.discarded = 0

    @property
    def runs(self) -> tuple[RunRecord, ...]:
        with self._lock:
            return tuple(self._runs)

    def write(self, run: RunRecord) -> None:
        with self._lock:
            if len(self._runs) == self._runs.maxlen:
                self.discarded += 1
            self._runs.append(run)

    def flush(self) -> None:
        """Nothing is buffered."""

    def close(self) -> None:
        """Runs stay readable after closing."""
