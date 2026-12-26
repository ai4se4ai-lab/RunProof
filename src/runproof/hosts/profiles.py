"""What each host reads, where, and in which shape. Sources and dates are in docs/hosts/compatibility.md.

To support another host, add a profile here and a guide in docs/hosts. No other module changes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from ..errors import ConfigurationError

Scope = Literal["project", "user"]
SERVER_NAME = "runproof"


@dataclass(frozen=True, slots=True)
class Location:
    """Paths relative to the project root or the home directory."""

    config: str
    skill: str


@dataclass(frozen=True, slots=True)
class HostProfile:
    id: str
    name: str
    config_format: Literal["json", "toml"]
    entry_path: tuple[str, ...]
    entry: Callable[[str, list[str]], dict[str, Any]]
    project: Location | None
    user: Location | None
    documentation: str
    restart: str
    approval: str
    native: str
    remove_native: str
    alternative_config: str | None = None  # an equivalent file that wins when it already exists


def _plain(command: str, args: list[str]) -> dict[str, Any]:
    return {"command": command, "args": args}


def _stdio(command: str, args: list[str]) -> dict[str, Any]:
    return {"type": "stdio", "command": command, "args": args}


def _copilot(command: str, args: list[str]) -> dict[str, Any]:
    return {"type": "stdio", "command": command, "args": args, "tools": ["*"]}


def _opencode(command: str, args: list[str]) -> dict[str, Any]:
    return {"type": "local", "command": [command, *args]}


PROFILES = (
    HostProfile(
        "claude-code", "Claude Code", "json", ("mcpServers", SERVER_NAME), _stdio,
        Location(".mcp.json", ".claude/skills/runproof"), None,
        "https://code.claude.com/docs/en/mcp",
        "Start a new Claude Code session in the project.",
        "Claude Code asks you to approve a server from .mcp.json, and asks again before tool use.",
        "claude plugin marketplace add PATH_TO_RUNPROOF_CHECKOUT, then claude plugin install runproof@srvmind",
        "claude plugin uninstall runproof@srvmind",
    ),
    HostProfile(
        "codex", "OpenAI Codex", "toml", ("mcp_servers", SERVER_NAME), _plain,
        Location(".codex/config.toml", ".agents/skills/runproof"),
        Location(".codex/config.toml", ".agents/skills/runproof"),
        "https://learn.chatgpt.com/docs/extend/mcp",
        "Start a new Codex session in the project.",
        "Codex reads project configuration only after you trust the project.",
        "codex plugin marketplace add PATH_TO_RUNPROOF_CHECKOUT, then codex plugin add runproof@srvmind",
        "codex plugin remove runproof@srvmind",
    ),
    HostProfile(
        "gemini-cli", "Gemini CLI", "json", ("mcpServers", SERVER_NAME), _plain,
        Location(".gemini/settings.json", ".gemini/skills/runproof"),
        Location(".gemini/settings.json", ".gemini/skills/runproof"),
        "https://geminicli.com/docs/tools/mcp-server/",
        "Restart Gemini CLI in the project.",
        "Gemini CLI connects project servers only in trusted folders, and asks before it activates a skill.",
        "gemini extensions install PATH_TO_RUNPROOF_CHECKOUT/integrations/bundles/gemini-cli",
        "gemini extensions uninstall runproof",
    ),
    HostProfile(
        "cursor", "Cursor (Grok Build)", "json", ("mcpServers", SERVER_NAME), _stdio,
        Location(".cursor/mcp.json", ".cursor/skills/runproof"),
        Location(".cursor/mcp.json", ".cursor/skills/runproof"),
        "https://docs.grok.com/build/agents-window/mcp",
        "Reload the window, then enable the server under Customize.",
        "The host asks before it runs a tool, unless you change its approval settings.",
        "none verified; integrations/bundles/agent-plugin follows the Agent Plugins format this host documents",
        "remove the plugin under Customize",
    ),
    HostProfile(
        "copilot-vscode", "GitHub Copilot in VS Code", "json", ("mcpServers", SERVER_NAME), _copilot,
        Location(".mcp.json", ".github/skills/runproof"),
        Location(".copilot/mcp-config.json", ".copilot/skills/runproof"),
        "https://code.visualstudio.com/docs/agents/reference/mcp-configuration",
        "Reload the window and check MCP Servers under Chat: Open Customizations.",
        "Works in a trusted workspace with the Copilot harness. GitHub-hosted agents cannot reach a local server.",
        "none verified",
        "not applicable",
    ),
    HostProfile(
        "windsurf", "Windsurf (Devin Desktop)", "json", ("mcpServers", SERVER_NAME), _plain,
        Location(".devin/mcp_config.json", ".devin/skills/runproof"),
        Location(".config/devin/mcp_config.json", ".config/devin/skills/runproof"),
        "https://docs.devin.ai/desktop/devin-local/customizations",
        "Refresh the MCP list on the Customize page.",
        "The agent asks before it calls an MCP tool.",
        "none verified",
        "not applicable",
    ),
    HostProfile(
        "cline", "Cline", "json", ("mcpServers", SERVER_NAME), _plain,
        None,
        Location(".cline/data/settings/cline_mcp_settings.json", ".cline/skills/runproof"),
        "https://docs.cline.bot/mcp/mcp-overview",
        "Restart the Cline CLI. The IDE extension keeps its own settings file, so add the snippet there.",
        "Cline asks before it calls a tool that is not auto-approved. RunProof never sets autoApprove.",
        "none verified",
        "not applicable",
    ),
    HostProfile(
        "opencode", "OpenCode", "json", ("mcp", "servers", SERVER_NAME), _opencode,
        Location("opencode.json", ".opencode/skills/runproof"),
        Location(".config/opencode/opencode.json", ".config/opencode/skills/runproof"),
        "https://opencode.ai/docs/mcp-servers/",
        "Restart OpenCode in the project.",
        "OpenCode's permission settings decide whether a tool call needs approval.",
        "none verified",
        "not applicable",
        alternative_config="opencode.jsonc",
    ),
)  # fmt: skip
HOST_IDS = tuple(p.id for p in PROFILES)


def get_profile(host: str) -> HostProfile:
    for profile in PROFILES:
        if profile.id == host:
            return profile
    raise ConfigurationError(f"unknown host; choose from {', '.join(HOST_IDS)}")
