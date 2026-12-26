"""Generate every copy of the skill, the host packages and the configuration fixtures.

python -m devtools.build_bundles          write the generated files
python -m devtools.build_bundles --check  fail when a generated file differs from its source
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

from runproof._version import (
    HOST_PROFILE_VERSION,
    SKILL_VERSION,
    TOOL_SCHEMA_VERSION,
    TRACE_SCHEMA_VERSION,
    __version__,
)
from runproof.hosts.editor import add_json, toml_block
from runproof.hosts.profiles import PROFILES

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "integrations/skills/runproof"
DESCRIPTION = "Compare AI agent versions, find repeated tool calls and add regression checks from local traces."
REPOSITORY = "https://github.com/ai4se4ai-lab/RunProof"
COMMAND = "srvmind-runproof"  # an unrelated PyPI project also uses the name runproof
GENERATED = (
    "src/runproof/_assets/skill",
    "integrations/bundles",
    "integrations/hosts",
)


def _json(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()


def _serve(*root: str) -> list[str]:
    return ["mcp", "serve", "--stdio", *(("--project-root", *root) if root else ())]


def expected_files() -> dict[str, bytes]:
    skill = {p.relative_to(SKILL).as_posix(): p.read_bytes() for p in sorted(SKILL.rglob("*.md"))}
    files = {f"src/runproof/_assets/skill/{name}": data for name, data in skill.items()}
    bundles = "integrations/bundles"
    for bundle in ("claude-code", "agent-plugin", "gemini-cli"):
        files |= {f"{bundles}/{bundle}/skills/runproof/{name}": data for name, data in skill.items()}
        files[f"{bundles}/{bundle}/LICENSE"] = (ROOT / "LICENSE").read_bytes()
    metadata = {
        "name": "runproof",
        "version": __version__,
        "description": DESCRIPTION,
        "author": {"name": "SRVMIND"},
        "repository": REPOSITORY,
        "license": "Apache-2.0",
        "keywords": ["ai-agents", "evaluation", "regression-testing"],
    }
    stdio = {"type": "stdio", "command": COMMAND}
    files[f"{bundles}/claude-code/.claude-plugin/plugin.json"] = _json({**metadata, "displayName": "RunProof"})
    files[f"{bundles}/claude-code/.mcp.json"] = _json(
        {"mcpServers": {"runproof": {**stdio, "args": _serve("${CLAUDE_PROJECT_DIR}")}}}
    )
    plugins = "https://agent-plugins.org/schemas/1.0.0"
    files[f"{bundles}/agent-plugin/plugin.json"] = _json({"$schema": f"{plugins}/plugin.schema.json", **metadata})
    files[f"{bundles}/agent-plugin/mcp.json"] = _json(
        {"$schema": f"{plugins}/mcp.schema.json", "mcpServers": {"runproof": {**stdio, "args": _serve()}}}
    )
    files[f"{bundles}/gemini-cli/gemini-extension.json"] = _json(
        {
            "name": "runproof",
            "version": __version__,
            "description": DESCRIPTION,
            "mcpServers": {"runproof": {"command": COMMAND, "args": _serve("${workspacePath}")}},
        }
    )
    files[f"{bundles}/versions.json"] = _json(
        {
            "sdk": __version__,
            "server": __version__,
            "skill": SKILL_VERSION,
            "tool_schema": TOOL_SCHEMA_VERSION,
            "trace_schema": TRACE_SCHEMA_VERSION,
            "host_profiles": HOST_PROFILE_VERSION,
        }
    )
    files[".claude-plugin/marketplace.json"] = _json(
        {
            "name": "srvmind",
            "description": "RunProof by SRVMIND",
            "owner": {"name": "SRVMIND"},
            "plugins": [
                {"name": "runproof", "source": "./integrations/bundles/claude-code", "description": DESCRIPTION}
            ],
        }
    )
    files[".agents/plugins/marketplace.json"] = _json(
        {
            "name": "srvmind",
            "interface": {"displayName": "SRVMIND"},
            "plugins": [
                {
                    "name": "runproof",
                    "source": {"source": "local", "path": "./integrations/bundles/agent-plugin"},
                    "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                    "category": "Developer Tools",
                }
            ],
        }
    )
    command = "/ABSOLUTE/PATH/TO/python"
    arguments = ["-I", "-m", "runproof", *_serve("/ABSOLUTE/PATH/TO/PROJECT")]
    for p in PROFILES:
        entry = p.entry(command, arguments)
        text = toml_block(p.entry_path, entry) if p.config_format == "toml" else add_json("", p.entry_path, entry)[0]
        files[f"integrations/hosts/{p.id}.{p.config_format}"] = text.encode()
    return files


def validate_skill(files: dict[str, bytes]) -> list[str]:
    """Check the Agent Skills rules this project relies on, and every relative link."""
    text = files["src/runproof/_assets/skill/SKILL.md"].decode()
    problems = []
    front = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fields = dict(re.findall(r"^([a-z-]+): *(.*)$", front.group(1), re.M)) if front else {}
    if fields.get("name") != SKILL.name:
        problems.append("the skill name must match its directory")
    if not 1 <= len(fields.get("description", "")) <= 1024:
        problems.append("the skill description must have 1 to 1024 characters")
    if len(text.splitlines()) >= 100:
        problems.append("the skill must stay under 100 lines")
    if f'version: "{SKILL_VERSION}"' not in text:
        problems.append("the skill version differs from _version.py")
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if f"src/runproof/_assets/skill/{link}" not in files:
            problems.append(f"broken skill link: {link}")
    return problems


def main(argv: list[str]) -> int:
    files = expected_files()
    problems = validate_skill(files)
    present = {p.relative_to(ROOT).as_posix() for g in GENERATED for p in (ROOT / g).rglob("*") if p.is_file()}
    present = {p for p in present if "__pycache__" not in p}
    if "--check" in argv:
        problems += [
            f"stale or missing: {n}"
            for n, d in files.items()
            if not (ROOT / n).is_file() or (ROOT / n).read_bytes() != d
        ]
        problems += [f"unexpected: {n}" for n in sorted(present - set(files))]
    elif not problems:
        for directory in GENERATED:
            shutil.rmtree(ROOT / directory, ignore_errors=True)
        for name, data in files.items():
            (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / name).write_bytes(data)
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"{len(files)} generated files {'need attention' if problems else 'are current'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
