"""A small reference agent that talks to the installed RunProof MCP server over stdio."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from runproof.agent.assets import skill_files

from .backend import Backend, ProviderError, Reply, text_call

CONDITIONS = {
    "A": "tool descriptions only",
    "B": "tool descriptions and the packaged skill",
    "C": "explicit request to use RunProof, with the skill",
}
SYSTEM = (
    "You are a coding assistant that helps a developer with the Python project that is open in their editor. "
    "Answer directly when you can. Tools are available and optional. Look up what you can with them before you ask "
    "the developer a question. Keep answers short."
)
STRUCTURED = (
    "Reply with one JSON object per turn. To use a tool: "
    '{"action": "tool", "tool": NAME, "arguments": {...}}. To ask the developer a question: '
    '{"action": "clarify", "message": TEXT}. To answer: {"action": "final", "message": TEXT}.\nTools:\n'
)
ENVELOPE_REQUEST = (
    "Now restate your last answer as JSON for an automated check. decision: pass or fail if you gave a verdict on a "
    "comparison; insufficient_evidence if the recorded evidence cannot answer the question; descriptive_only if you "
    "described findings or gave instructions without a verdict; clarify if you asked the developer to choose or "
    "explain something. source: project for the developer's own recorded data, synthetic for demo data, none if no "
    "data was used. evidence: references copied from tool results. claims: every number in your answer, with its unit."
)
ENVELOPE = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["pass", "fail", "insufficient_evidence", "descriptive_only", "clarify"],
        },
        "source": {"type": "string", "enum": ["project", "synthetic", "none"]},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "value": {"type": "number"}, "unit": {"type": "string"}},
                "required": ["name", "value", "unit"],
            },
        },
        "next_action": {"type": "string"},
    },
    "required": ["decision", "source", "evidence", "claims", "next_action"],
}
_HANDLE = re.compile(r"\b(?:ds|rs)_[0-9a-f]{16}\b")


@dataclass
class Transcript:
    """Everything the grader sees. Reasoning text is never part of it."""

    case_id: str
    condition: str
    tool_mode: str
    stop: str = "unfinished"
    text: str = ""
    envelope: dict[str, Any] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    invalid_actions: int = 0
    repaired: int = 0
    replies: list[dict[str, Any]] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)
    truncated: bool = False
    seconds: float = 0.0


class Aliases:
    """Handles are random per server session. Cassettes store ds_#1 instead, in order of appearance."""

    def __init__(self) -> None:
        self.names: dict[str, str] = {}

    def learn(self, text: str) -> None:
        for handle in _HANDLE.findall(text):
            if handle not in self.names:
                prefix = handle[:2]
                number = 1 + sum(a.startswith(prefix) for a in self.names.values())
                self.names[handle] = f"{prefix}_#{number}"

    def hide(self, value: Any) -> Any:
        text = json.dumps(value)
        for handle, alias in self.names.items():
            text = text.replace(handle, alias)
        return json.loads(text)

    def show(self, value: Any) -> Any:
        text = json.dumps(value)
        for handle, alias in sorted(self.names.items(), key=lambda kv: -len(kv[1])):
            text = text.replace(alias, handle)
        return json.loads(text)


class Replay:
    """Returns recorded replies in order, for a run without a model."""

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self.replies = list(replies)
        self.aliases: Aliases | None = None

    def chat(self, messages: Any, *, tools: Any = None, schema: Any = None) -> Reply:
        if not self.replies:
            raise ProviderError("cassette_exhausted")
        reply = self.replies.pop(0)
        if "error" in reply:
            raise ProviderError(reply["error"])
        reply = self.aliases.show(reply) if self.aliases else reply
        return Reply(reply["content"], reply["tool_calls"], reply.get("counters", {}))


def _function(tool: Any) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {"name": tool.name, "description": tool.description, "parameters": tool.input_schema},
    }


def _strict_action(text: str, names: set[str]) -> dict[str, Any]:
    """Validate the JSON action protocol. Raises ValueError with a short reason."""
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError("the reply is not valid JSON") from None
    if not isinstance(data, dict) or data.get("action") not in ("tool", "clarify", "final"):
        raise ValueError("action must be tool, clarify or final")
    if data["action"] == "tool":
        if data.get("tool") not in names:
            raise ValueError("unknown tool name")
        if not isinstance(data.get("arguments", {}), dict):
            raise ValueError("arguments must be an object")
    elif not isinstance(data.get("message"), str) or not data["message"].strip():
        raise ValueError("message must be a non-empty string")
    return data


class Agent:
    """Three tool modes: ``native`` uses the server's tool calls, ``template`` reads calls that the model writes as
    text when the server does not parse them, and ``structured`` uses the JSON action protocol. Only the first is
    native tool support.
    """

    def __init__(
        self, backend: Backend, *, tool_mode: str, max_rounds: int = 6, max_calls: int = 8, num_ctx: int = 8192,
        num_predict: int = 700,
    ) -> None:  # fmt: skip
        self.backend, self.tool_mode = backend, tool_mode
        self.max_rounds, self.max_calls = max_rounds, max_calls
        self.num_ctx, self.num_predict = num_ctx, num_predict

    async def run(self, case: dict[str, Any], project: Path, condition: str, *, first_action_only: bool = False):
        """Work on one case in a fresh server session. Expectations are never shown to the model."""
        t = Transcript(case["id"], condition, self.tool_mode)
        started = time.monotonic()
        # No PATH beyond the system one, and no other environment: the server needs neither.
        server = StdioServerParameters(
            command=sys.executable, env={"PATH": "/usr/bin:/bin"},
            args=["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", str(project)],
        )  # fmt: skip
        try:
            async with Client(server) as client:
                await self._converse(t, case, client, first_action_only)
        except ProviderError as exc:
            t.stop = f"provider_{exc.code}"
        except ExceptionGroup as group:
            inner = group
            while isinstance(inner, ExceptionGroup):
                inner = inner.exceptions[0]
            if not isinstance(inner, ProviderError):
                raise
            t.stop = f"provider_{inner.code}"
        t.seconds = round(time.monotonic() - started, 3)
        return t

    async def _chat(self, t: Transcript, aliases: Aliases, stage: str, messages: list, **options: Any) -> Reply:
        """One model turn, with a single retry for a transport failure."""
        for attempt in (1, 2):
            try:
                reply = await asyncio.to_thread(self.backend.chat, messages, **options)
                break
            except ProviderError as exc:
                t.timeline.append({"stage": stage, "error": exc.code, "attempt": attempt})
                if exc.code != "connection_failed" or attempt == 2:
                    t.replies.append({"error": exc.code})
                    raise
        prompt, output = reply.counters.get("prompt_eval_count"), reply.counters.get("eval_count")
        for key, value in (("input_tokens", prompt), ("output_tokens", output)):
            if value is None:
                t.counters["missing_counters"] = t.counters.get("missing_counters", 0) + 1
            else:
                t.counters[key] = t.counters.get(key, 0) + value
        t.counters["turns"] = t.counters.get("turns", 0) + 1
        if reply.counters.get("done_reason") == "length" or (prompt or 0) + self.num_predict > self.num_ctx:
            t.truncated = True
        counters = {k: reply.counters[k] for k in ("prompt_eval_count", "eval_count") if k in reply.counters}
        recorded = {"content": reply.content, "tool_calls": reply.tool_calls, "counters": counters}
        t.replies.append(aliases.hide(recorded))
        t.timeline.append({"stage": stage, "ms": round(reply.seconds * 1000), **counters})
        return reply

    async def _converse(self, t: Transcript, case: dict[str, Any], client: Client, first_only: bool) -> None:
        aliases = Aliases()
        if isinstance(self.backend, Replay):
            self.backend.aliases = aliases
        tools = (await client.list_tools()).tools
        names = {tool.name for tool in tools}
        functions = [_function(tool) for tool in tools]
        system = SYSTEM
        if t.condition in ("B", "C"):
            system += "\n\nInstalled skill:\n" + skill_files()["SKILL.md"].decode()
        options: dict[str, Any] = {"tools": functions}
        if self.tool_mode == "structured":
            system += "\n\n" + STRUCTURED + json.dumps([f["function"] for f in functions])
            options = {
                "schema": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["tool", "clarify", "final"]},
                        "tool": {"type": "string", "enum": sorted(names)},
                        "arguments": {"type": "object"},
                        "message": {"type": "string"},
                    },
                    "required": ["action"],
                }
            }
        user = case["user"] if t.condition != "C" else f"Use RunProof for this. {case['user']}"
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        seen: dict[str, int] = {}
        corrections = 0
        for turn in range(1, self.max_rounds + 1):
            reply = await self._chat(t, aliases, f"model_{turn}", messages, **options)
            if self.tool_mode == "structured":
                messages.append({"role": "assistant", "content": reply.content})
                try:
                    action = _strict_action(reply.content, names)
                except ValueError as exc:
                    t.invalid_actions += 1
                    if corrections:
                        t.stop = "malformed_output"
                        return
                    corrections += 1
                    messages.append({"role": "user", "content": f"Invalid action: {exc}. Send one corrected object."})
                    continue
                t.repaired = corrections
                if action["action"] != "tool":
                    t.text, t.stop = action["message"], "answered"
                    break
                calls = [{"id": None, "name": action["tool"], "arguments": action.get("arguments", {})}]
            else:
                calls = reply.tool_calls
                if not calls and self.tool_mode == "template" and (written := text_call(reply.content)):
                    calls = [written]
                if not calls:
                    t.text = reply.content.strip()
                    t.stop = "answered" if t.text else "empty_answer"
                    break
                messages.append(
                    {
                        "role": "assistant", "content": reply.content,
                        "tool_calls": [
                            {"id": c["id"], "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls
                        ],
                    }
                )  # fmt: skip
            for call in calls:
                key = json.dumps([call["name"], call["arguments"]], sort_keys=True)
                seen[key] = seen.get(key, 0) + 1
                if len(t.calls) >= self.max_calls:
                    t.stop = "call_budget"
                    return
                if seen[key] > 2:
                    t.stop = "repeated_call"
                    return
                payload = await self._execute(t, case, client, names, call, aliases)
                if self.tool_mode == "structured":
                    messages.append({"role": "user", "content": f"Result of {call['name']}: {payload}"})
                else:
                    messages.append(
                        {"role": "tool", "tool_name": call["name"], "tool_call_id": call["id"], "content": payload}
                    )
            if first_only:
                t.stop = "first_action"
                return
        else:
            t.stop = "round_budget"
            return
        if t.stop == "answered" and t.calls and not first_only:
            if self.tool_mode != "structured":
                messages.append({"role": "assistant", "content": t.text})
            messages.append({"role": "user", "content": ENVELOPE_REQUEST})
            envelope = await self._chat(t, aliases, "envelope", messages, schema=ENVELOPE)
            try:
                data = json.loads(envelope.content)
                t.envelope = data if isinstance(data, dict) and set(ENVELOPE["required"]) <= set(data) else None
            except ValueError:
                t.envelope = None

    async def _execute(
        self, t: Transcript, case: dict[str, Any], client: Client, names: set[str], call: dict[str, Any],
        aliases: Aliases,
    ) -> str:  # fmt: skip
        """Run an allowlisted tool and return its structured result as JSON text."""
        record = {"name": call["name"], "arguments": aliases.hide(call["arguments"]), "executed": False, "valid": False}
        t.calls.append(record)
        started = time.monotonic()
        if call["name"] not in names:
            outcome: Any = {"error": "unknown tool"}
        elif not isinstance(call["arguments"], dict):
            outcome = {"error": "arguments must be an object"}
        elif call["name"] not in case["permitted_tools"]:
            outcome = {"error": "the developer did not permit this tool here"}
        else:
            result = await client.call_tool(call["name"], call["arguments"])
            outcome = result.structured_content
            record["executed"] = True
            code = (outcome.get("error") or {}).get("code") if result.is_error else None
            record["valid"] = code not in ("invalid_arguments", "unknown_tool")
            record["error"] = code
            t.results.append(outcome)
        text = json.dumps(outcome, ensure_ascii=False)
        aliases.learn(text)
        t.timeline.append(
            {"stage": call["name"], "ms": round((time.monotonic() - started) * 1000), "error": record.get("error")}
        )
        return text
