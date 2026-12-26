"""Preview, apply, verify and remove one host registration."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Any

from .._version import HOST_PROFILE_VERSION, __version__
from ..agent.assets import skill_files
from ..config import DEFAULT_DIRECTORY
from ..errors import ConfigurationError
from ..storage.files import atomic_write, ensure_private_directory
from .editor import (
    UnsafeEdit,
    add_json,
    add_toml,
    lookup,
    parse_jsonc,
    parse_toml,
    remove_json,
    remove_toml,
    toml_block,
)
from .profiles import PROFILES, HostProfile, Location, Scope, get_profile

MAX_CONFIG = 4_194_304


@dataclass(slots=True)
class Plan:
    """What a command will do or did. ``changes`` is empty when everything is already in place."""

    host: HostProfile
    scope: Scope
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    manual: str | None = None
    applied: bool = False


@dataclass(frozen=True, slots=True)
class _Target:
    profile: HostProfile
    scope: Scope
    base: Path
    project: Path
    config: Path
    skill: Path
    receipt: Path


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def server_command(project_root: Path) -> tuple[str, list[str]]:
    """An absolute interpreter and separate arguments.

    ``-I`` keeps the project directory and PYTHONPATH off the import path, so that files in a repository
    cannot replace the server's modules.
    """
    arguments = ["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", str(project_root)]
    return os.path.abspath(sys.executable), arguments


def _target(host: str, scope: Scope, project_root: Path, home: Path | None) -> _Target:
    profile = get_profile(host)
    project = Path(os.path.realpath(project_root))
    if not project.is_dir():
        raise ConfigurationError("the project directory does not exist")
    location: Location | None = profile.project if scope == "project" else profile.user
    if location is None:
        other = "user" if scope == "project" else "project"
        raise ConfigurationError(
            f"{profile.name} has no supported {scope} scope for this installer. "
            f"Review and choose the other scope explicitly: --scope {other}"
        )
    base = project if scope == "project" else (home or Path.home())
    config = base / location.config
    if profile.alternative_config is not None:
        alternative = config.with_name(profile.alternative_config)
        config = alternative if alternative.exists() else config
    receipt = base / DEFAULT_DIRECTORY / f"agent-receipt-{host}-{scope}.json"
    return _Target(profile, scope, base, project, config, base / location.skill, receipt)


def _guard(path: Path, base: Path) -> None:
    """Refuse symbolic links anywhere between the base directory and the destination."""
    current = path
    while current != base:
        if current.is_symlink():
            raise ConfigurationError("refusing to follow a symbolic link in the configuration path")
        current = current.parent


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    if not path.is_file() or path.stat().st_size > MAX_CONFIG:
        raise ConfigurationError("the host configuration is not a regular file of reasonable size")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise UnsafeEdit("the host configuration is not UTF-8 text") from None


def _read_receipt(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_bytes())
        # A repository can contain a receipt, so its paths must not lead anywhere else.
        names = [PurePath(n) for n in (data["config"], *data["files"])]
        safe = not any(n.is_absolute() or n.drive or ".." in n.parts for n in names)
        if data["kind"] == "runproof-agent-receipt" and isinstance(data["files"], dict) and safe:
            return dict(data)
    except (ValueError, KeyError, TypeError):
        pass
    raise ConfigurationError("the RunProof receipt is damaged; review the host configuration by hand")


def _parse(profile: HostProfile, text: str) -> Any:
    return parse_toml(text) if profile.config_format == "toml" else parse_jsonc(text)


def _snippet(profile: HostProfile, entry: dict[str, Any]) -> str:
    if profile.config_format == "toml":
        return toml_block(profile.entry_path, entry)
    nested: Any = entry
    for key in reversed(profile.entry_path):
        nested = {key: nested}
    return json.dumps(nested, indent=2, ensure_ascii=False) + "\n"


def _sharing(target: _Target) -> list[tuple[Path, dict[str, Any]]]:
    """Receipts of other host profiles whose registration lives in the same configuration file."""
    found = []
    for profile in PROFILES:
        location = profile.project if target.scope == "project" else profile.user
        if profile.id == target.profile.id or location is None or target.base / location.config != target.config:
            continue
        receipt = target.receipt.with_name(f"agent-receipt-{profile.id}-{target.scope}.json")
        data = _read_receipt(receipt)
        if data is not None:
            found.append((receipt, data))
    return found


def verify_interpreter() -> None:
    """The exact command written to the configuration must be able to import this package and the SDK."""
    if sys.version_info < (3, 11) or importlib.util.find_spec("mcp") is None:
        raise ConfigurationError(
            "the MCP server needs Python 3.11 or later and the mcp extra. Install it with: "
            'python -m pip install "PATH_TO_RUNPROOF[mcp]". Without it, use the CLI: runproof agent demo'
        )
    probe = "import runproof, mcp; print(runproof.__version__)"
    result = subprocess.run(
        [sys.executable, "-I", "-c", probe], capture_output=True, text=True, timeout=60, check=False
    )
    if result.returncode != 0 or result.stdout.strip() != __version__:
        raise ConfigurationError(
            "this interpreter cannot load RunProof in isolated mode. Install RunProof and its mcp extra in a "
            "virtual environment, then run setup from there"
        )


def setup(
    host: str, scope: Scope, project_root: Path, *, apply: bool = False, home: Path | None = None
) -> Plan:  # fmt: skip
    """Register the server and the skill. With ``apply=False`` nothing is written."""
    target = _target(host, scope, project_root, home)
    profile = target.profile
    for path in (target.config, target.skill, target.receipt):
        _guard(path, target.base)
    verify_interpreter()
    command, args = server_command(target.project)
    entry = profile.entry(command, args)
    plan = Plan(profile, scope)
    receipt = _read_receipt(target.receipt)
    writes: dict[Path, bytes] = {}

    skill = {target.skill / name: data for name, data in skill_files().items()}
    owned = {} if receipt is None else receipt["files"]
    existing = {p for p in target.skill.rglob("*") if p.is_file()} if target.skill.exists() else set()
    for path in existing:
        relative = path.relative_to(target.base).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        ours = owned.get(relative) == digest or (path in skill and path.read_bytes() == skill[path])
        if not ours:
            raise ConfigurationError(
                "a different or modified runproof skill is already installed there; move it away before running setup"
            )
    writes.update({p: d for p, d in skill.items() if not p.exists() or p.read_bytes() != d})
    if writes:
        plan.changes.append(f"write {len(writes)} skill files to {target.skill}")

    entry_record: dict[str, Any] | None = None if receipt is None else receipt["entry"]
    try:
        text = _read_text(target.config)
        current = lookup(_parse(profile, text), profile.entry_path)
        if current is None:
            new_text, created = _add(profile, text, entry)
            entry_record = {"fingerprint": fingerprint(entry), "value": entry, "created_parents": created,
                            "created_file": not target.config.exists()}  # fmt: skip
            writes[target.config] = new_text.encode()
            plan.changes.append(f"register the '{profile.entry_path[-1]}' server in {target.config}")
        elif current == entry:
            if entry_record is None:
                plan.notes.append(
                    "The server entry already exists and was not created by this setup, so removal keeps it."
                )
        elif entry_record is not None and fingerprint(current) == entry_record["fingerprint"]:
            stripped = _remove(profile, text, entry_record)
            new_text, created = _add(profile, stripped, entry)
            entry_record = {**entry_record, "fingerprint": fingerprint(entry), "value": entry,
                            "created_parents": max(created, entry_record["created_parents"])}  # fmt: skip
            writes[target.config] = new_text.encode()
            plan.changes.append(f"update the '{profile.entry_path[-1]}' server in {target.config}")
        elif any(data["entry"] is not None for _, data in _sharing(target)):
            plan.notes.append("Another RunProof registration already covers this file, so its entry is shared.")
        else:
            raise ConfigurationError(
                f"{target.config.name} already has a different '{profile.entry_path[-1]}' server. "
                "Rename or remove it first; RunProof will not replace it"
            )
    except UnsafeEdit as exc:
        plan.manual = _snippet(profile, entry)
        plan.notes.append(f"Automatic editing is not safe here: {exc}. Add the snippet by hand.")

    plan.notes += [
        f"Command: {command} {' '.join(args)}",
        "Tools: six read-only tools over stdio. The server makes no network requests and reads only this "
        f"project's {DEFAULT_DIRECTORY} directory.",
        "Privacy: your assistant may send tool results to its model provider. Results hold counts, code-level "
        "names and opaque references. Use the CLI alone if your policy forbids that.",
        f"Approval: {profile.approval}",
        f"Restart: {profile.restart}",
    ]
    if scope == "project":
        plan.notes.append("The entry contains an absolute path for this machine, so do not commit it for others.")
    else:
        plan.notes.append(f"User scope: the server stays bound to this one project ({target.project}).")
    if apply and (writes or receipt is None):
        files = {p.relative_to(target.base).as_posix(): hashlib.sha256(d).hexdigest() for p, d in skill.items()}
        document = {
            "schema_version": "1.0", "kind": "runproof-agent-receipt", "host": host, "scope": scope,
            "runproof_version": __version__, "profile_version": HOST_PROFILE_VERSION,
            "config": target.config.relative_to(target.base).as_posix(), "entry": entry_record, "files": files,
        }  # fmt: skip
        ensure_private_directory(target.receipt.parent)
        writes[target.receipt] = json.dumps(document, indent=2).encode() + b"\n"
        _commit(writes, [], target.base)
        plan.applied = True
    return plan


def _add(profile: HostProfile, text: str, entry: dict[str, Any]) -> tuple[str, int]:
    if profile.config_format == "toml":
        return add_toml(text, profile.entry_path, entry), 0
    return add_json(text, profile.entry_path, entry)


def _remove(profile: HostProfile, text: str, record: dict[str, Any]) -> str:
    if profile.config_format == "toml":
        return remove_toml(text, profile.entry_path, record["value"])
    return remove_json(text, profile.entry_path, record["created_parents"])


def _commit(writes: dict[Path, bytes], deletes: list[Path], base: Path) -> None:
    """Apply all changes, or restore every file to its previous content."""
    previous = {p: (p.read_bytes(), p.stat().st_mode & 0o777) if p.exists() else None for p in (*writes, *deletes)}
    created: list[Path] = []
    try:
        for path, data in writes.items():
            missing = [
                d
                for d in (path.parent, *path.parent.parents)
                if d != base and not d.exists() and d.is_relative_to(base)
            ]
            path.parent.mkdir(parents=True, exist_ok=True)
            created += missing
            old = previous[path]
            atomic_write(
                path,
                data,
                0o644 if old is None and path.parent.name != DEFAULT_DIRECTORY else (old[1] if old else 0o600),
            )
        for path in deletes:
            path.unlink(missing_ok=True)
    except BaseException:
        for path, old in previous.items():
            if old is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, old[0], old[1])
        for directory in sorted(created, key=lambda d: -len(d.parts)):
            if directory.exists() and not any(directory.iterdir()):
                directory.rmdir()
        raise


def remove(host: str, scope: Scope, project_root: Path, *, apply: bool = False, home: Path | None = None) -> Plan:
    """Undo ``setup`` using its receipt. Modified entries and files are never deleted."""
    target = _target(host, scope, project_root, home)
    for path in (target.config, target.skill, target.receipt):
        _guard(path, target.base)
    plan = Plan(target.profile, scope)
    receipt = _read_receipt(target.receipt)
    if receipt is None:
        plan.notes.append("No RunProof registration was found for this host and scope. Nothing to remove.")
        return plan
    config = target.config
    if target.base / receipt["config"] != config:
        raise ConfigurationError("the RunProof receipt names another configuration file; review it by hand")
    writes: dict[Path, bytes] = {}
    deletes: list[Path] = []
    record = receipt["entry"]
    sharing = _sharing(target)
    if record is not None and sharing:
        # The last host that uses this file removes the entry, so ownership moves on.
        path, data = sharing[0]
        if data["entry"] is None:
            writes[path] = json.dumps({**data, "entry": record}, indent=2).encode() + b"\n"
        plan.notes.append(f"The server entry stays because {data['host']} uses the same file.")
    elif record is not None:
        text = _read_text(config)
        current = lookup(_parse(target.profile, text), target.profile.entry_path)
        if current is None:
            plan.notes.append("The server entry was already gone.")
        elif fingerprint(current) != record["fingerprint"]:
            raise ConfigurationError(
                f"the RunProof entry in {config.name} was modified after setup; review it and remove it by hand"
            )
        else:
            stripped = _remove(target.profile, text, record)
            if record["created_file"] and _parse(target.profile, stripped) == {} and stripped.strip() in ("", "{}"):
                deletes.append(config)
            else:
                writes[config] = stripped.encode()
            plan.changes.append(f"remove the '{target.profile.entry_path[-1]}' server from {config}")
    kept = 0
    for name, digest in receipt["files"].items():
        path = target.base / name
        _guard(path, target.base)
        if not path.is_relative_to(target.skill) or not path.is_file():
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            deletes.append(path)
        else:
            kept += 1
    if kept:
        plan.notes.append(f"{kept} skill files were modified after setup and are kept.")
    skill_count = sum(p.is_relative_to(target.skill) for p in deletes)
    if skill_count:
        plan.changes.append(f"delete {skill_count} skill files from {target.skill}")
    plan.notes.append(f"Restart: {target.profile.restart}")
    if apply:
        _commit(writes, [*deletes, target.receipt], target.base)
        for path in deletes:
            directory = path.parent
            while directory != target.base and directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
                directory = directory.parent
        plan.applied = True
    return plan


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


def check(host: str, scope: Scope, project_root: Path, *, home: Path | None = None) -> list[Check]:
    """Verify each local component. This cannot prove that the host itself loaded the skill."""
    target = _target(host, scope, project_root, home)
    results: list[Check] = []
    try:
        verify_interpreter()
        results.append(Check("interpreter", True, f"runproof {__version__} loads in isolated mode"))
    except ConfigurationError as exc:
        return [Check("interpreter", False, str(exc))]
    fix = f"run: runproof agent setup --host {host} --scope {scope} --apply"
    try:
        receipt = _read_receipt(target.receipt)
        entry = lookup(_parse(target.profile, _read_text(target.config)), target.profile.entry_path)
    except ConfigurationError as exc:
        return [*results, Check("configuration", False, str(exc))]
    if entry is None:
        results.append(Check("configuration", False, f"no server entry in {target.config.name}; {fix}"))
        return results
    command = entry.get("command")
    launch = command if isinstance(command, list) else [command, *entry.get("args", [])]
    expected = list(server_command(target.project)[0:1]) + server_command(target.project)[1]
    if launch != expected:
        results.append(Check("configuration", False, f"the entry points to another interpreter or project; {fix}"))
        return results
    results.append(Check("configuration", True, f"registered in {target.config.name}"))
    wanted = skill_files()
    good = all((target.skill / n).is_file() and (target.skill / n).read_bytes() == d for n, d in wanted.items())
    results.append(Check("skill files", good, "complete and unmodified" if good else f"missing or modified; {fix}"))
    results.append(Check("receipt", receipt is not None, "present" if receipt else f"missing; {fix}"))
    from ..mcp_server.probe import probe

    results += [Check(name, ok, detail) for name, ok, detail in probe(launch)]
    return results
