from __future__ import annotations

import os
import secrets
import threading
from pathlib import Path

from ..domain.records import RunRecord, encode_run
from .files import ensure_private_directory, open_append, write_all


class JsonlSink:
    """Append one JSON object per run. The file is opened on first use, never at import or construction.

    A process-local lock serializes writers. Nothing here locks across processes: use one shard per
    process (``process_shards=True``) and read the directory. A forked child switches to its own shard.
    """

    def __init__(self, path: Path, *, process_shards: bool = False) -> None:
        self._base = Path(os.path.abspath(path))  # fixed at creation, so a later chdir has no effect
        self._sharded = process_shards
        self._lock = threading.Lock()
        self._fd: int | None = None
        self._pid = os.getpid()
        self.path = self._shard_path() if process_shards else self._base

    def _shard_path(self) -> Path:
        token = f"{os.getpid()}-{secrets.token_hex(4)}"
        return self._base.with_name(f"{self._base.stem}.shard-{token}{self._base.suffix or '.jsonl'}")

    def _check_process(self) -> None:
        if os.getpid() != self._pid:
            # Inherited state belongs to the parent, including a lock that may be held there.
            self._lock = threading.Lock()
            self._fd = None
            self._pid = os.getpid()
            self.path = self._shard_path()

    def write(self, run: RunRecord) -> None:
        data = encode_run(run)
        self._check_process()
        with self._lock:
            if self._fd is None:
                ensure_private_directory(self.path.parent)
                self._fd = open_append(self.path)
            write_all(self._fd, data)

    def flush(self) -> None:
        self._check_process()
        with self._lock:
            if self._fd is not None:
                os.fsync(self._fd)

    def close(self) -> None:
        self._check_process()
        with self._lock:
            fd, self._fd = self._fd, None
            if fd is not None:
                os.close(fd)
