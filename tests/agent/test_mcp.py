"""The installed server as a subprocess, driven by the official client."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import pytest

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters

from runproof import GatePolicy, compare
from runproof.agent.contracts import INSTRUCTIONS, OUTPUT_SCHEMA, TOOLS
from runproof.agent.session import AgentSession
from runproof.mcp_server.probe import probe
from runproof.mcp_server.server import build_server

from ..unit.test_storage import write
from .test_session import record

SERVE = ["-I", "-m", "runproof", "mcp", "serve", "--stdio"]

# Fails any attempt to open an internet socket inside the server process.
NO_NETWORK = """
import socket, sys
def refuse(*a, **k): raise RuntimeError("network")
socket.socket.connect = socket.socket.bind = socket.create_connection = socket.getaddrinfo = refuse
from runproof.cli.main import main
sys.exit(main(sys.argv[1:]))
"""


def server(*extra, code=None):
    args = ["-I", "-c", code, *SERVE[3:]] if code else SERVE
    return StdioServerParameters(command=sys.executable, args=[*args, *extra], env={"PATH": "/usr/bin:/bin"})


async def test_six_tools_over_stdio_without_network(tmp_path):
    before, after = record("a", "baseline", [True, True]), record("b", "candidate", [True, False])
    async with Client(server("--project-root", ".", code=NO_NETWORK)) as client:
        assert client.instructions == INSTRUCTIONS and client.server_info.name == "runproof"
        tools = (await client.list_tools()).tools
        assert [t.name for t in tools] == [t.name for t in TOOLS]
        for tool in tools:
            assert tool.annotations.read_only_hint and not tool.annotations.open_world_hint
            assert tool.input_schema["additionalProperties"] is False and tool.output_schema == OUTPUT_SCHEMA

        async def call(name, **arguments):
            result = await client.call_tool(f"runproof_{name}", arguments)
            assert result.content[0].text and not result.is_error, result
            return result.structured_content

        assert (await call("demo"))["decision"] == "pass"
        assert (await call("demo", scenario="regression"))["decision"] == "fail"  # a negative decision, not an error
        found = await call("discover")
        pair = found["data"]["pairs"][0]
        result = await call("compare", baseline=pair["baseline"], candidate=pair["candidate"])
        assert result["decision"] == compare(before, after, policy=GatePolicy(True, 0)).decision == "fail"
        analysis = await call("analyze", dataset=pair["baseline"])
        await call("evidence", result=analysis["result"], reference="F1")
        assert "policy init" in (await call("recipe", topic="ci"))["data"]["content"]
        failed = await client.call_tool("runproof_analyze", {"dataset": "bad", "x": 1})
        assert failed.is_error and failed.structured_content["error"]["code"] == "invalid_arguments"
        unknown = await client.call_tool("runproof_shell", {"command": "ls"})
        assert unknown.is_error
        write(".runproof/a.jsonl", *before[:1])
        stale = await client.call_tool("runproof_analyze", {"dataset": pair["baseline"]})
        assert stale.structured_content["error"]["code"] == "stale_handle"


async def test_missing_project_directory_still_serves_the_demo():
    async with Client(server("--project-root", ".")) as client:
        assert (await client.call_tool("runproof_discover", {})).structured_content["source_kind"] == "none"
        assert (await client.call_tool("runproof_demo", {})).structured_content["decision"] == "pass"


async def test_older_protocol_clients_are_supported():
    async with Client(server("--project-root", "."), mode="legacy") as client:
        assert (await client.call_tool("runproof_demo", {})).structured_content["decision"] == "pass"


async def test_cancelled_calls_leave_the_server_usable(monkeypatch):
    import time

    session = AgentSession(None)
    release = []
    original = session._tools["runproof_recipe"]

    def slow(**kw):
        while not release:
            time.sleep(0.005)
        return original(**kw)

    session._tools["runproof_recipe"] = slow
    async with Client(build_server(session)) as client:
        task = asyncio.create_task(client.call_tool("runproof_recipe", {"topic": "ci"}))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.append(True)
        assert (await client.call_tool("runproof_demo", {})).structured_content["decision"] == "pass"


async def test_time_limit_returns_an_error():
    import time

    session = AgentSession(None)
    session._tools["runproof_recipe"] = lambda **kw: time.sleep(0.3)
    async with Client(build_server(session, timeout=0.05)) as client:
        result = await client.call_tool("runproof_recipe", {"topic": "ci"})
        assert result.is_error and "time limit" in result.content[0].text


def test_malformed_input_and_shutdown():
    process = subprocess.run(
        [sys.executable, *SERVE], input="this is not json\n{}\n", capture_output=True, text=True, timeout=30
    )
    assert "Traceback" not in process.stderr
    for line in process.stdout.splitlines():  # stdout carries protocol messages only
        assert json.loads(line)["jsonrpc"] == "2.0"


def test_help_without_the_extra(monkeypatch, capsys):
    from runproof.cli.main import main

    real = __import__("importlib.util", fromlist=["x"]).find_spec
    monkeypatch.setattr("importlib.util.find_spec", lambda name, *a: None if name == "mcp" else real(name, *a))
    assert main(["mcp", "serve", "--stdio"]) == 2
    assert "[mcp]" in capsys.readouterr().err


def test_bad_startup_options():
    for extra in (["--project-root", "missing"], ["--evidence-dir", "missing"]):
        result = subprocess.run(
            [sys.executable, *SERVE, *extra], capture_output=True, text=True, stdin=subprocess.DEVNULL
        )
        assert result.returncode == 2 and result.stdout == ""


def test_probe_reports_a_broken_command():
    ((name, ok, detail),) = probe([sys.executable, "-c", "raise SystemExit(3)"], timeout=20)
    assert name == "server start" and not ok and "terminal" in detail


async def test_portable_plugin_does_not_mistake_its_own_folder_for_the_project(tmp_path):
    """Codex starts plugin servers inside the plugin cache and says nothing about the open project."""
    record("a", "baseline", [True])
    parameters = server()
    parameters.env["PLUGIN_ROOT"] = str(tmp_path)
    parameters.cwd = tmp_path
    async with Client(parameters) as client:
        result = await client.call_tool("runproof_discover", {})
        assert result.is_error and result.structured_content["error"]["code"] == "no_project"
        assert "agent setup" in result.structured_content["next_action"]
        assert (await client.call_tool("runproof_demo", {})).structured_content["decision"] == "pass"
