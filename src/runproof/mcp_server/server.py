"""Expose ``AgentSession`` over MCP. All behaviour lives in the session; this module only translates."""

from __future__ import annotations

import functools
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .._version import __version__
from ..agent.contracts import INSTRUCTIONS, OUTPUT_SCHEMA, TOOLS
from ..agent.session import AgentSession

CALL_TIMEOUT_SECONDS = 30.0


def tool_list() -> list[types.Tool]:
    return [
        types.Tool(
            name=t.name,
            title=t.title,
            description=t.description,
            input_schema=t.input_schema,
            output_schema=OUTPUT_SCHEMA,
            annotations=types.ToolAnnotations(
                title=t.title, read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
            ),
        )
        for t in TOOLS
    ]


def build_server(session: AgentSession, *, timeout: float = CALL_TIMEOUT_SECONDS) -> Server[Any]:
    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tool_list())

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        # A worker thread keeps the protocol responsive, so that a client can cancel a long call.
        work = functools.partial(session.call, params.name, params.arguments)
        with anyio.move_on_after(timeout):
            result = await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result.text)],
                structured_content=result.data,
                is_error=result.is_error,
            )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="RunProof stopped after its time limit. Use the CLI.")],
            is_error=True,
        )

    return Server(
        "runproof",
        version=__version__,
        title="RunProof",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def serve_stdio(project_root: Path | None, evidence_dirs: Sequence[str], expose_labels: bool) -> None:
    """Serve until the client disconnects. stdout carries protocol messages only."""
    logging.basicConfig(stream=sys.stderr, level=logging.ERROR, format="runproof mcp: %(levelname)s %(name)s")
    server = build_server(AgentSession(project_root, evidence_dirs, expose_labels=expose_labels))

    async def run() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())

    anyio.run(run)
