from __future__ import annotations

from typing import Protocol

from ..domain.records import RunRecord


class Sink(Protocol):
    """Destination for completed runs. Implementations must be safe to call from several threads."""

    def write(self, run: RunRecord) -> None: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...
