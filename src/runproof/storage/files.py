"""Owner-only, symlink-refusing and atomic file operations."""

from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path

from ..errors import ConfigurationError

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_BINARY = getattr(os, "O_BINARY", 0)


def ensure_private_directory(directory: Path) -> None:
    """Create a trace directory for the owner only and keep its contents out of git."""
    if directory.is_dir():
        return
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    marker = directory / ".gitignore"
    if not marker.exists():
        atomic_write(marker, b"# Raw RunProof traces stay local.\n*\n")


def open_append(path: Path) -> int:
    if path.is_symlink():
        raise OSError("refusing to write through a symbolic link")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | _NOFOLLOW | _BINARY, 0o600)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError("the trace destination is not a regular file")
    return fd


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Write a sibling temporary file and rename it into place."""
    if path.is_symlink():
        raise ConfigurationError("refusing to replace a symbolic link")
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _BINARY, mode)
    try:
        try:
            write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
