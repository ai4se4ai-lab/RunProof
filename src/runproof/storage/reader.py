"""Bounded, strict reading of trace files. Problems are reported by line number, never by content."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, NoReturn

from ..domain.records import RunRecord, run_from_dict
from ..errors import DataError

MAX_LINE_BYTES = 4_194_304
MAX_FILE_BYTES = 536_870_912
MAX_RUNS = 100_000
MAX_FILES = 1_000
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_BINARY = getattr(os, "O_BINARY", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)


@dataclass(frozen=True, slots=True)
class Issue:
    """A skipped line. ``code`` is stable; ``detail`` never contains data from the file."""

    file: str
    line: int
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class Dataset:
    runs: tuple[RunRecord, ...]
    issues: tuple[Issue, ...]
    fingerprint: str
    files: tuple[Path, ...]


def trace_files(path: Path) -> list[Path]:
    """Expand a file, a directory of shards, or a project file with sibling process shards."""
    if path.is_dir():
        files = sorted(p for p in path.glob("*.jsonl") if p.is_file() and not p.is_symlink())
        if not files:
            raise DataError("the directory contains no .jsonl trace files")
    else:
        shards = sorted(path.parent.glob(f"{_glob_escape(path.stem)}.shard-*{path.suffix}"))
        files = ([path] if path.exists() or not shards else []) + [p for p in shards if not p.is_symlink()]
    if len(files) > MAX_FILES:
        raise DataError(f"more than {MAX_FILES} trace files; select a smaller directory")
    return files


def _glob_escape(text: str) -> str:
    return "".join(f"[{c}]" if c in "*?[" else c for c in text)


def open_regular(path: Path, max_bytes: int = MAX_FILE_BYTES) -> BinaryIO:
    """Open a bounded regular file. The final path component may not be a symbolic link."""
    try:
        if path.is_symlink():
            raise DataError("refusing to read through a symbolic link")
        fd = os.open(path, os.O_RDONLY | _NOFOLLOW | _BINARY | _NONBLOCK)
    except FileNotFoundError:
        raise DataError("input file not found") from None
    except IsADirectoryError:
        raise DataError("expected a file but found a directory") from None
    except OSError:
        raise DataError("input file could not be opened") from None
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise DataError("input is not a regular file")
    if info.st_size > max_bytes:
        os.close(fd)
        raise DataError(f"input file is larger than the {max_bytes}-byte limit")
    return os.fdopen(fd, "rb")


def _reject_constant(_: str) -> NoReturn:
    raise ValueError("non-finite number")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def load_json(data: bytes) -> Any:
    """Parse strict JSON: UTF-8 only, no NaN or Infinity, no duplicate keys."""
    return json.loads(data.decode("utf-8"), parse_constant=_reject_constant, object_pairs_hook=_unique_object)


def _lines(handle: BinaryIO, digest: Any) -> Iterator[tuple[int, bytes, bool]]:
    number = 0
    while line := handle.readline(MAX_LINE_BYTES + 1):
        number += 1
        digest.update(line)
        if len(line) > MAX_LINE_BYTES and not line.endswith(b"\n"):
            while rest := handle.readline(MAX_LINE_BYTES):
                digest.update(rest)
                if rest.endswith(b"\n"):
                    break
            yield number, b"", True
        else:
            yield number, line, False


def read_dataset(path: str | os.PathLike[str], *, strict: bool = False) -> Dataset:
    """Read a trace file or directory.

    Invalid lines are skipped and listed in ``issues``. With ``strict=True`` the first one raises.
    """
    runs: list[RunRecord] = []
    issues: list[Issue] = []
    seen: set[str] = set()
    digest = hashlib.sha256()
    files = trace_files(Path(path))
    for file in files:
        with open_regular(file) as handle:
            for number, line, oversized in _lines(handle, digest):
                if not oversized and not line.strip():
                    continue
                code = detail = ""
                if oversized:
                    code, detail = "oversized_record", f"record exceeds {MAX_LINE_BYTES} bytes"
                else:
                    try:
                        run = run_from_dict(load_json(line))
                        if run.run_id in seen:
                            code, detail = "duplicate_run_id", "run identifier already seen"
                        else:
                            seen.add(run.run_id)
                            runs.append(run)
                    except DataError as exc:
                        code, detail = "invalid_record", str(exc)
                    except (ValueError, RecursionError):
                        if line.endswith(b"\n"):
                            code, detail = "invalid_json", "line is not valid JSON"
                        else:
                            code = "partial_trailing_line"
                            detail = "the last line is incomplete, probably from an interrupted write"
                if code:
                    if strict:
                        raise DataError(f"{file.name} line {number}: {detail}")
                    issues.append(Issue(file.name, number, code, detail))
                if len(runs) > MAX_RUNS:
                    raise DataError(f"more than {MAX_RUNS} runs; split the dataset")
    return Dataset(tuple(runs), tuple(issues), digest.hexdigest(), tuple(files))
