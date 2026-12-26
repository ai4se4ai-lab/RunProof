"""Validated configuration. Explicit options win over environment settings, which win over defaults.

``RUNPROOF_DISABLED=1`` is the one exception: it always wins.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .domain.records import clean_label
from .errors import ConfigurationError

DEFAULT_DIRECTORY = ".runproof"
_PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_TRUE = {"1", "true", "yes", "on"}


def is_disabled() -> bool:
    """Read on every root run so that the switch works without a code change."""
    return os.environ.get("RUNPROOF_DISABLED", "").strip().lower() in _TRUE


def validate_project(project: object) -> str:
    if not isinstance(project, str) or not _PROJECT.match(project) or project.endswith("."):
        raise ConfigurationError(
            "project must be 1-64 characters, start with a letter or digit, and use only "
            "letters, digits, dots, underscores and hyphens"
        )
    if project.split(".")[0].lower() in _RESERVED:
        raise ConfigurationError("project is a reserved device name on Windows")
    return project


def trace_directory(directory: str | os.PathLike[str] | None = None) -> Path:
    chosen = directory if directory is not None else (os.environ.get("RUNPROOF_DIR") or DEFAULT_DIRECTORY)
    if "\x00" in os.fspath(chosen):
        raise ConfigurationError("the trace directory contains an invalid character")
    return Path(chosen)


def project_trace_path(project: str, directory: str | os.PathLike[str] | None = None) -> Path:
    """The single definition of where ``project`` is stored, shared by the SDK and the CLI."""
    return trace_directory(directory) / f"{validate_project(project)}.jsonl"


@dataclass(frozen=True, slots=True)
class RunProofConfig:
    """Client options.

    ``path`` overrides the location derived from ``directory`` and ``project``. ``strict`` raises
    ``InstrumentationError`` for recording failures and is meant for tests. ``process_shards`` writes one
    file per process, which is required when several processes record the same project.
    """

    project: str = "default"
    path: str | os.PathLike[str] | None = None
    directory: str | os.PathLike[str] | None = None
    strict: bool = False
    process_shards: bool = False
    max_spans_per_run: int = 1_000
    max_record_bytes: int = 1_048_576
    synthetic: bool = False

    def __post_init__(self) -> None:
        validate_project(self.project)
        clean_label(self.project, "project")
        if self.path is not None and (not os.fspath(self.path) or "\x00" in os.fspath(self.path)):
            raise ConfigurationError("path is empty or contains an invalid character")
        if self.path is not None and self.directory is not None:
            raise ConfigurationError("choose either path or directory, not both")
        if not 1 <= self.max_spans_per_run <= 100_000:
            raise ConfigurationError("max_spans_per_run must be between 1 and 100000")
        if not 4_096 <= self.max_record_bytes <= 4_194_304:
            raise ConfigurationError("max_record_bytes must be between 4096 and 4194304")

    def resolve_path(self) -> Path:
        if self.path is not None:
            return Path(self.path)
        return project_trace_path(self.project, self.directory)
