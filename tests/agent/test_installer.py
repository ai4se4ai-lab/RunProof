"""Editing host files must change one entry and nothing else."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import random
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
jsonschema = pytest.importorskip("jsonschema")

from runproof import ConfigurationError
from runproof.agent.assets import skill_files
from runproof.cli.main import main
from runproof.hosts import installer
from runproof.hosts.editor import UnsafeEdit, add_json, add_toml, parse_jsonc, parse_toml, remove_json, remove_toml
from runproof.hosts.profiles import HOST_IDS, PROFILES, get_profile

from ..conftest import ROOT

ENTRY = {"type": "stdio", "command": "/a b/python", "args": ["-m", 'q"uote', "é"]}
PATH = ("mcpServers", "runproof")

DOCUMENTS = [
    "", "{}", "{}\n", "{ }", "{\n}\n", '{"a":1}', '{\n  "a": 1\n}\n', '{\n    "a": [1, 2,],\n}\n', '{\n\t"a": {"b": {}}\n}\n',
    '{"mcpServers":{}}', '{\n  "mcpServers": {\n  }\n}\n', '{\n  "mcpServers": {\n    "other": {"command": "x"}\n  },\n  "z": null\n}\n',
    '{\n  // a comment with "quotes" and { braces }\n  "mcpServers": {\n    /* block */\n    "other": {"command": "x"}, // trailing\n  },\n}\n',
    '{\r\n  "a": "//not a comment",\r\n  "mcpServers": { "other": { "u": "http://x" } }\r\n}\r\n', '\ufeff{\n  "a": 1\n}\n',
    '{\n  "mcpServers": {\n    // only a comment\n  }\n}\n', '{"a": "\\"}", "b": -1.5e3, "c": [true, false, null, "]"]}',
]  # fmt: skip


@pytest.mark.parametrize("text", DOCUMENTS)
def test_json_add_keeps_everything_and_remove_restores_it(text):
    new, created = add_json(text, PATH, ENTRY)
    before, after = parse_jsonc(text), parse_jsonc(new)
    assert after["mcpServers"].pop("runproof") == ENTRY
    if created:
        assert after.pop("mcpServers") == {}
    assert after == before
    for comment in ("// a comment", "/* block */", "// trailing", "// only a comment"):
        assert (comment in new) == (comment in text)
    assert ("\r\n" in new) == ("\r\n" in text) and "\n" not in new.replace("\r\n", "") if "\r\n" in text else True
    restored = remove_json(new, PATH, created)
    assert parse_jsonc(restored) == before
    if parse_jsonc(text):  # non-empty documents come back byte for byte
        assert restored.replace(" ", "").replace("\n", "") == text.replace(" ", "").replace("\n", "")


def test_typical_documents_are_restored_exactly():
    for text in DOCUMENTS[5:9] + DOCUMENTS[11:15]:
        new, created = add_json(text, PATH, ENTRY)
        assert remove_json(new, PATH, created) == text


def test_random_documents_survive_a_round_trip():
    rng = random.Random(7)

    def value(depth=0):
        if depth < 3 and rng.random() < 0.6:
            return {f"k{i}": value(depth + 1) for i in range(rng.randrange(4))}
        return rng.choice([1, "x{}//,", None, [1, {"a": []}], True])

    for _ in range(300):
        data = {f"k{i}": value() for i in range(rng.randrange(4))}
        if rng.random() < 0.6:
            data["mcpServers"] = {f"s{i}": value() for i in range(rng.randrange(3))}
        items = list(data.items())
        rng.shuffle(items)
        text = json.dumps(dict(items), indent=rng.choice([None, 2, 4, "\t"]))
        new, created = add_json(text, PATH, ENTRY)
        assert parse_jsonc(remove_json(new, PATH, created)) == dict(items)


def test_removal_keeps_later_edits():
    new, created = add_json('{\n  "a": 1\n}\n', PATH, ENTRY)
    edited = add_json(new, ("mcpServers", "mine"), {"command": "y"})[0]
    assert parse_jsonc(remove_json(edited, PATH, created)) == {"a": 1, "mcpServers": {"mine": {"command": "y"}}}


@pytest.mark.parametrize("text", ["[1]", "{", '{"a" 1}', '{"a":1} x', "{'a':1}", '{"a":1 "b":2}', "/* open", '{"mcpServers": 3}',
                                  '{"mcpServers":{},"mcpServers":{}}', '{"a":' * 300 + "1" + "}" * 300, '{"a": [1 2]}'])  # fmt: skip
def test_unclear_json_is_refused(text):
    with pytest.raises(UnsafeEdit):
        add_json(text, PATH, ENTRY)


TOML = [
    "",
    'model = "x"\n',
    '# note\n[mcp_servers.other]\ncommand = "y" # keep\n',
    "a = 1",
    'a = 1\r\n[t]\r\nb = "é"\r\n',
]


@pytest.mark.skipif(sys.version_info < (3, 11), reason="needs tomllib")
def test_toml_round_trip_and_refusals():
    path, entry = ("mcp_servers", "runproof"), {"command": "C:\\a b\\python", "args": ["-m", 'q"']}
    for text in TOML:
        new = add_toml(text, path, entry)
        assert new.startswith(text) and parse_toml(new)["mcp_servers"]["runproof"] == entry
        assert remove_toml(new, path, entry).rstrip() == text.rstrip()
    assert remove_toml(add_toml(TOML[2], path, entry), path, entry) == TOML[2]
    for text in ("mcp_servers = {}\n", "a = ", '[mcp_servers.runproof]\ncommand = "z"\n'):
        with pytest.raises(UnsafeEdit):
            add_toml(text, path, entry)
    with pytest.raises(UnsafeEdit):
        remove_toml(add_toml("", path, entry).replace("-m", "-x"), path, entry)


def tree(*roots):
    return {str(p): p.read_bytes() for root in roots for p in sorted(Path(root).rglob("*")) if p.is_file()}


@pytest.fixture
def place(tmp_path):
    project, home = tmp_path / "my project é", tmp_path / "fake home"
    project.mkdir()
    home.mkdir()
    return project, home


SCOPES = [(p.id, s) for p in PROFILES for s, loc in (("project", p.project), ("user", p.user)) if loc]


@pytest.mark.parametrize(("host", "scope"), SCOPES)
def test_full_cycle_for_every_host(place, host, scope):
    project, home = place
    profile = get_profile(host)
    base = project if scope == "project" else home
    location = profile.project if scope == "project" else profile.user
    config = base / location.config
    config.parent.mkdir(parents=True, exist_ok=True)
    original = '# mine\nmodel = "x"\n' if profile.config_format == "toml" else '{\n  "mine": {"SECRET": "CANARY"}\n}\n'
    config.write_text(original)
    before = tree(project, home)

    plan = installer.setup(host, scope, project, home=home)
    assert plan.changes and not plan.applied and tree(project, home) == before  # a preview writes nothing
    assert "CANARY" not in " ".join([*plan.changes, *plan.notes])

    assert installer.setup(host, scope, project, apply=True, home=home).applied
    parse = parse_toml if profile.config_format == "toml" else parse_jsonc
    entry = installer.lookup(parse(config.read_text()), profile.entry_path)
    command, args = installer.server_command(project)
    assert entry == profile.entry(command, args) and str(project) in args
    assert {n: (base / location.skill / n).read_bytes() for n in skill_files()} == skill_files()
    receipt = json.loads((base / f".runproof/agent-receipt-{host}-{scope}.json").read_bytes())
    jsonschema.validate(receipt, json.loads((ROOT / "src/runproof/schemas/agent-receipt-v1.schema.json").read_text()))
    installed = tree(project, home)
    again = installer.setup(host, scope, project, apply=True, home=home)
    assert not again.changes and tree(project, home) == installed  # idempotent

    preview = installer.remove(host, scope, project, home=home)
    assert len(preview.changes) == 2 and tree(project, home) == installed
    installer.remove(host, scope, project, apply=True, home=home)
    after = tree(project, home)
    after.pop(str(base / ".runproof/.gitignore"))
    assert after == before
    assert not (base / location.skill).exists()
    assert not installer.remove(host, scope, project, apply=True, home=home).changes


@pytest.mark.parametrize("host", HOST_IDS)
def test_published_templates_match_the_installer(host):
    profile = get_profile(host)
    text = (ROOT / f"integrations/hosts/{host}.{profile.config_format}").read_text()
    if profile.config_format == "toml" and sys.version_info < (3, 11):
        pytest.skip("needs tomllib")
    data = parse_toml(text) if profile.config_format == "toml" else parse_jsonc(text)
    entry = installer.lookup(data, profile.entry_path)
    args = ["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", "/ABSOLUTE/PATH/TO/PROJECT"]
    assert entry == profile.entry("/ABSOLUTE/PATH/TO/python", args)


def test_missing_files_are_created_and_fully_removed(place):
    project, home = place
    installer.setup("cursor", "project", project, apply=True, home=home)
    installer.remove("cursor", "project", project, apply=True, home=home)
    assert sorted(p.relative_to(project).as_posix() for p in project.rglob("*")) == [
        ".runproof",
        ".runproof/.gitignore",
    ]


def test_unsupported_scope_is_never_switched_silently(place):
    with pytest.raises(ConfigurationError, match="--scope user"):
        installer.setup("cline", "project", place[0], home=place[1])
    with pytest.raises(ConfigurationError, match="--scope project"):
        installer.setup("claude-code", "user", place[0], home=place[1])


def test_conflicts_are_refused(place):
    project, home = place
    (project / ".mcp.json").write_text('{"mcpServers": {"runproof": {"command": "someone-else"}}}')
    with pytest.raises(ConfigurationError, match="different 'runproof' server"):
        installer.setup("claude-code", "project", project, apply=True, home=home)
    (project / ".mcp.json").unlink()
    skill = project / ".claude/skills/runproof/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine")
    with pytest.raises(ConfigurationError, match="modified runproof skill"):
        installer.setup("claude-code", "project", project, apply=True, home=home)
    assert skill.read_text() == "mine" and not (project / ".mcp.json").exists()


def test_modified_entries_and_skills_are_kept(place):
    project, home = place
    installer.setup("claude-code", "project", project, apply=True, home=home)
    skill = project / ".claude/skills/runproof/SKILL.md"
    skill.write_text("edited")
    installer.remove("claude-code", "project", project, apply=True, home=home)
    assert skill.read_text() == "edited" and not (project / ".mcp.json").exists()
    skill.unlink()
    installer.setup("claude-code", "project", project, apply=True, home=home)
    config = project / ".mcp.json"
    config.write_text(config.read_text().replace('"-I"', '"-X"'))
    snapshot = tree(project)
    for action in (installer.remove, installer.setup):
        with pytest.raises(ConfigurationError):
            action("claude-code", "project", project, apply=True, home=home)
    assert tree(project) == snapshot


def test_moved_interpreter_updates_our_own_entry(place, monkeypatch):
    project, home = place
    real = installer.server_command
    monkeypatch.setattr(installer, "server_command", lambda root: ("/old/python", real(root)[1]))
    installer.setup("opencode", "project", project, apply=True, home=home)
    monkeypatch.setattr(installer, "server_command", real)
    plan = installer.setup("opencode", "project", project, apply=True, home=home)
    assert any("update" in c for c in plan.changes) and "/old/python" not in (project / "opencode.json").read_text()
    installer.remove("opencode", "project", project, apply=True, home=home)
    assert not (project / "opencode.json").exists()


def test_hosts_that_share_a_file(place):
    project, home = place
    for first, second in itertools.permutations(("claude-code", "copilot-vscode")):
        installer.setup(first, "project", project, apply=True, home=home)
        plan = installer.setup(second, "project", project, apply=True, home=home)
        assert any("shared" in n for n in plan.notes)
        installer.remove(second, "project", project, apply=True, home=home)
        assert (project / ".mcp.json").exists()
        installer.setup(second, "project", project, apply=True, home=home)
        installer.remove(first, "project", project, apply=True, home=home)
        assert (project / ".mcp.json").exists(), "the remaining host still needs the entry"
        installer.remove(second, "project", project, apply=True, home=home)
        assert not (project / ".mcp.json").exists()


@pytest.mark.parametrize("failing", [1, 4, 9, 10])
def test_partial_failure_rolls_back(place, monkeypatch, failing):
    project, home = place
    (project / ".mcp.json").write_text('{"a": 1}')
    before = tree(project, home)
    real, calls = installer.atomic_write, itertools.count(1)

    def flaky(path, data, mode=0o600):
        if next(calls) == failing:
            raise OSError("disk full")
        real(path, data, mode)

    monkeypatch.setattr(installer, "atomic_write", flaky)
    with pytest.raises(OSError):
        installer.setup("claude-code", "project", project, apply=True, home=home)
    after = tree(project, home)
    after.pop(str(project / ".runproof/.gitignore"))
    assert after == before and not (project / ".claude").exists()


def test_unsafe_files_fall_back_to_a_snippet(place):
    project, home = place
    (project / ".mcp.json").write_text("{ broken")
    plan = installer.setup("claude-code", "project", project, apply=True, home=home)
    assert plan.manual and json.loads(plan.manual)["mcpServers"]["runproof"]["type"] == "stdio"
    assert (project / ".mcp.json").read_text() == "{ broken"


@pytest.mark.skipif(os.name != "posix", reason="symbolic links")
def test_symbolic_links_are_refused(place):
    project, home = place
    os.symlink(home, project / ".claude")
    with pytest.raises(ConfigurationError, match="symbolic link"):
        installer.setup("claude-code", "project", project, apply=True, home=home)
    assert not list(home.iterdir())


def test_damaged_receipt_stops_removal(place):
    project, home = place
    installer.setup("cursor", "project", project, apply=True, home=home)
    (project / ".runproof/agent-receipt-cursor-project.json").write_text("{}")
    with pytest.raises(ConfigurationError, match="receipt"):
        installer.remove("cursor", "project", project, apply=True, home=home)


@pytest.mark.parametrize("change", ["parent", "absolute", "config", "config_absolute"])
def test_a_forged_receipt_cannot_reach_other_files(place, change):
    """A repository can ship a receipt, so its paths are untrusted."""
    project, home = place
    installer.setup("cursor", "project", project, apply=True, home=home)
    victim = project / "important.txt"
    victim.write_text("keep")
    path = project / ".runproof/agent-receipt-cursor-project.json"
    data = json.loads(path.read_text())
    digest = hashlib.sha256(b"keep").hexdigest()
    if change == "parent":
        data["files"][".cursor/skills/runproof/../../../important.txt"] = digest
    elif change == "absolute":
        data["files"][str(victim)] = digest
    else:
        data["config"] = "important.txt" if change == "config" else str(home / "x.json")
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigurationError, match="receipt"):
        installer.remove("cursor", "project", project, apply=True, home=home)
    assert victim.read_text() == "keep"


def test_check_reports_each_component(place):
    project, home = place
    assert [c.ok for c in installer.check("codex", "project", project, home=home)] == [True, False]
    installer.setup("codex", "project", project, apply=True, home=home)
    results = installer.check("codex", "project", project, home=home)
    assert [c.name for c in results if c.ok] == [
        "interpreter", "configuration", "skill files", "receipt", "protocol", "tools", "demo call",
    ]  # fmt: skip
    (project / ".agents/skills/runproof/SKILL.md").unlink()
    assert not all(c.ok for c in installer.check("codex", "project", project, home=home))


def test_interpreter_problems_are_explained(monkeypatch):
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    with pytest.raises(ConfigurationError, match="mcp extra"):
        installer.verify_interpreter()


def test_a_repository_cannot_replace_the_server(place):
    project, _ = place
    (project / "runproof.py").write_text("raise SystemExit('hijacked')")
    (project / "json.py").write_text("raise SystemExit('hijacked')")
    os.chdir(project)
    from runproof.mcp_server.probe import probe

    command, args = installer.server_command(project)
    assert all(ok for _, ok, _ in probe([command, *args]))


def test_cli_flow(capsys):
    host = ["--host", "gemini-cli"]
    assert main(["agent", "setup", *host]) == 0 and "Preview" in capsys.readouterr().out
    assert main(["agent", "setup", *host, "--apply"]) == 0
    assert "Show me RunProof" in capsys.readouterr().out
    assert main(["agent", "check", *host]) == 0 and "does not prove" in capsys.readouterr().out
    assert main(["agent", "remove", *host, "--apply"]) == 0
    assert main(["agent", "check", *host]) == 2
    assert main(["agent", "list"]) == 0 and "gemini-cli" in capsys.readouterr().out
    assert main(["agent", "demo", "--scenario", "regression"]) == 0
    assert "case-011" in capsys.readouterr().out
    assert main(["agent", "demo", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "pass"
