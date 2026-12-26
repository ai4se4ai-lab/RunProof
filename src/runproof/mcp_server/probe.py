"""Start a registered server the way a host would, and make one harmless call."""

from __future__ import annotations

import tempfile

import anyio
from mcp import Client, StdioServerParameters

from ..agent.contracts import TOOLS


def probe(command: list[str], timeout: float = 45.0) -> list[tuple[str, bool, str]]:
    """Return (check, passed, detail) for negotiation, tool listing and the demo call."""
    results: list[tuple[str, bool, str]] = []

    async def run() -> None:
        # GUI hosts start servers with a minimal environment and an unrelated working directory.
        parameters = StdioServerParameters(
            command=command[0], args=command[1:], env={"PATH": "/usr/bin:/bin"}, cwd=tempfile.gettempdir()
        )
        async with Client(parameters) as client:
            results.append(("protocol", True, f"negotiated {client.protocol_version}"))
            names = {t.name for t in (await client.list_tools()).tools}
            complete = names == {t.name for t in TOOLS}
            results.append(("tools", complete, f"{len(names)} tools listed"))
            answer = await client.call_tool("runproof_demo", {})
            passed = not answer.is_error and (answer.structured_content or {}).get("decision") == "pass"
            results.append(("demo call", passed, "synthetic fixture passed" if passed else "unexpected result"))

    async def bounded() -> None:
        with anyio.fail_after(timeout):
            await run()

    try:
        anyio.run(bounded)
    except Exception as exc:
        results.append(
            ("server start", False, f"failed ({type(exc).__name__}); run the configured command in a terminal")
        )
    return results
