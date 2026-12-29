"""Dependency direction, version consistency and generated files."""

from __future__ import annotations

import ast
import re
import subprocess
import sys

import pytest

import runproof
from runproof import _version

from ..conftest import ROOT

SOURCE = ROOT / "src/runproof"
SHARED = {"_version", "errors"}
ALLOWED = {
    "domain": set(),
    "capture": {"domain"},
    "storage": {"domain"},
    "analysis": {"domain"},
    "evaluation": {"domain", "analysis"},
    "reporting": {"domain", "analysis"},
    "suite": {"domain", "storage"},
    "adapters": {"domain", "capture", "api", "config"},
    "hosts": {"agent", "config", "storage", "mcp_server"},
    "mcp_server": {"agent"},
}


def imports(path):
    package = path.relative_to(SOURCE).parts[:-1]
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = package[: len(package) - node.level + 1]
            full = [*base, *(node.module.split(".") if node.module else [])]
            yield from ([full[0]] if full else [a.name for a in node.names])
        elif isinstance(node, ast.Import):
            yield from ("!" + a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield "!" + node.module.split(".")[0]


@pytest.mark.parametrize("package", ALLOWED)
def test_dependency_direction(package):
    for path in (SOURCE / package).rglob("*.py"):
        used = {i for i in imports(path) if not i.startswith("!")} - SHARED - {package}
        assert used <= ALLOWED[package], f"{path.name} imports {used - ALLOWED[package]}"


def test_core_uses_only_the_standard_library():
    for path in SOURCE.rglob("*.py"):
        if path.parent.name in ("mcp_server",):
            continue
        third_party = (
            {i[1:] for i in imports(path) if i.startswith("!")}
            - set(sys.stdlib_module_names)
            - {"typing_extensions", "tomllib"}
        )
        assert not third_party, path


def test_core_never_opens_the_network():
    for path in SOURCE.rglob("*.py"):
        used = {i[1:] for i in imports(path) if i.startswith("!")}
        assert not used & {
            "socket",
            "http",
            "urllib",
            "ssl",
            "ftplib",
            "smtplib",
            "webbrowser",
            "pickle",
            "marshal",
            "shelve",
        }, path
        assert not re.search(r"\b(eval|exec|os\.system)\(|shell=True", path.read_text()), path


def test_generated_files_are_current():
    result = subprocess.run(
        [sys.executable, "-m", "devtools.build_bundles", "--check"], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_public_names_exist():
    assert all(hasattr(runproof, name) for name in runproof.__all__)
    assert runproof.__version__ == _version.__version__ and (SOURCE / "py.typed").exists()
