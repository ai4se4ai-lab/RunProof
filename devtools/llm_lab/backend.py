"""A loopback-only Ollama client, model resolution and capability probes.

Another local server can be added by providing an object with the same ``chat`` method.
"""

from __future__ import annotations

import http.client
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .profiles import Profile

LOOPBACK = ("127.0.0.1", "::1", "localhost")
MAX_BODY = 8_388_608


class Blocked(Exception):
    """The run cannot start. ``code`` says which requirement is missing."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ProviderError(Exception):
    """The local model server failed or returned something unusable."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Reply:
    content: str
    tool_calls: list[dict[str, Any]]
    counters: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0


class Backend(Protocol):
    def chat(
        self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None = None, schema: Any = None
    ) -> Reply: ...


COUNTERS = (
    "prompt_eval_count", "eval_count", "total_duration", "load_duration", "prompt_eval_duration", "eval_duration",
    "done_reason",
)  # fmt: skip


class Transport:
    """Plain HTTP to one loopback address. Proxy settings are ignored and redirects are refused."""

    def __init__(self, host: str = "127.0.0.1", port: int = 11434) -> None:
        if host not in LOOPBACK:
            raise Blocked("not_loopback", "the lab only talks to a loopback address")
        self.host, self.port = host, port

    def request(self, method: str, path: str, body: Any = None, timeout: float = 30) -> Any:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            data = None if body is None else json.dumps(body).encode()
            connection.request(method, path, data, {"Content-Type": "application/json"})
            response = connection.getresponse()
            raw = response.read(MAX_BODY + 1)
        except TimeoutError:
            raise ProviderError("timeout") from None
        except (OSError, http.client.HTTPException) as exc:
            raise ProviderError("connection_failed", type(exc).__name__) from None
        finally:
            connection.close()
        if 300 <= response.status < 400:
            raise ProviderError("redirect_refused")
        if len(raw) > MAX_BODY:
            raise ProviderError("oversized_response")
        try:
            parsed = json.loads(raw)
        except ValueError:
            raise ProviderError("invalid_json") from None
        if response.status != 200:
            message = str(parsed.get("error", ""))[:200] if isinstance(parsed, dict) else ""
            code = "insufficient_memory" if "memory" in message.lower() else f"http_{response.status}"
            raise ProviderError(code, message)
        return parsed


@dataclass(frozen=True, slots=True)
class Model:
    """What was resolved and how it was run."""

    requested: str
    resolved: str
    digest: str
    quantization: str | None
    parameter_size: str | None
    family: str | None
    context_length: int | None
    capabilities: tuple[str, ...]
    ollama_version: str


def resolve(transport: Transport, profile: Profile) -> Model:
    """Map the requested name to local weights, or say exactly what is missing."""
    try:
        version = transport.request("GET", "/api/version")["version"]
        installed = {m["name"]: m for m in transport.request("GET", "/api/tags")["models"]}
    except ProviderError as exc:
        raise Blocked("missing_runtime", f"no local Ollama server answered ({exc.code})") from None
    found = [name for name in (profile.requested, *profile.aliases) if name in installed]
    if not found:
        listing = ", ".join(sorted(installed)) or "none"
        raise Blocked("missing_weights", f"{profile.requested} is not installed. Installed tags: {listing}")
    if len({installed[name]["digest"] for name in found}) > 1:
        raise Blocked("ambiguous_model", f"{' and '.join(found)} differ; select one tag in the profile")
    name = found[0]
    entry = installed[name]
    if entry.get("remote_host") or entry.get("remote_model") or name.endswith("cloud"):
        raise Blocked("remote_only", f"{name} runs on a remote service, not on local weights")
    shown = transport.request("POST", "/api/show", {"model": name})
    if shown.get("remote_host") or shown.get("remote_model"):
        raise Blocked("remote_only", f"{name} runs on a remote service, not on local weights")
    info = shown.get("model_info", {})
    details = shown.get("details", {})
    context = next((v for k, v in info.items() if k.endswith(".context_length")), None)
    return Model(
        profile.requested, name, entry["digest"], details.get("quantization_level"), details.get("parameter_size"),
        details.get("family"), context, tuple(shown.get("capabilities", ())), version,
    )  # fmt: skip


class Ollama:
    """Non-streaming chat with fixed options. ``observe`` sees every raw response before anyone else."""

    def __init__(
        self, transport: Transport, model: Model, profile: Profile, *, seed: int,
        observe: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:  # fmt: skip
        self.transport, self.model, self.profile, self.seed, self.observe = transport, model, profile, seed, observe

    def chat(
        self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None = None, schema: Any = None
    ) -> Reply:
        body: dict[str, Any] = {
            "model": self.model.resolved, "messages": messages, "stream": False, "keep_alive": "10m",
            "options": {**self.profile.options, "seed": self.seed},
        }  # fmt: skip
        if self.profile.think is not None and "thinking" in self.model.capabilities:
            body["think"] = self.profile.think
        if tools:
            body["tools"] = tools
        if schema is not None:
            body["format"] = schema
        started = time.monotonic()
        raw = self.transport.request("POST", "/api/chat", body, timeout=self.profile.timeout_seconds)
        seconds = time.monotonic() - started
        if self.observe is not None:
            self.observe(raw)
        return parse_reply(raw, seconds)


def parse_reply(raw: Any, seconds: float = 0.0) -> Reply:
    """Keep content, tool calls and counters. Reasoning text is dropped here and never stored."""
    message = raw.get("message") if isinstance(raw, dict) else None
    if not isinstance(message, dict):
        raise ProviderError("invalid_response")
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise ProviderError("invalid_tool_call")
        calls.append({"id": call.get("id"), "name": function["name"], "arguments": function.get("arguments")})
    counters = {k: raw[k] for k in COUNTERS if k in raw}
    return Reply(str(message.get("content") or ""), calls, counters, seconds)


TOY_TOOL = {
    "type": "function",
    "function": {
        "name": "get_temperature",
        "description": "Read the temperature of a room in the building.",
        "parameters": {"type": "object", "properties": {"room": {"type": "string"}}, "required": ["room"]},
    },
}
TOY_SCHEMA = {"type": "object", "properties": {"color": {"type": "string"}}, "required": ["color"]}


def text_call(content: str) -> dict[str, Any] | None:
    """A tool call that the model wrote as JSON text, which the server did not turn into ``tool_calls``."""
    text = content.strip()
    for opening, closing in (("```json", "```"), ("```", "```"), ("<tool_call>", "</tool_call>")):
        if text.startswith(opening) and text.endswith(closing):
            text = text[len(opening) : -len(closing)].strip()
            break
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if isinstance(data, dict) and set(data) == {"name", "arguments"} and isinstance(data["name"], str):
        return {"id": None, **data}
    return None


def probe(backend: Backend) -> dict[str, Any]:
    """Observe chat, native tool calls and schema output on toy inputs. Names prove nothing."""
    results: dict[str, Any] = {}
    reply = backend.chat([{"role": "user", "content": "Reply with the single word ready."}])
    results["chat"] = bool(reply.content.strip())
    results["cold_seconds"] = round(reply.seconds, 2)
    question = [{"role": "user", "content": "What is the temperature in room 12?"}]
    reply = backend.chat(question, tools=[TOY_TOOL])
    calls = reply.tool_calls
    results["native_tools"] = bool(
        calls and calls[0]["name"] == "get_temperature" and isinstance(calls[0]["arguments"], dict)
    )
    written = text_call(reply.content)
    results["template_tools"] = bool(not calls and written and written["name"] == "get_temperature")
    try:
        text = backend.chat([{"role": "user", "content": "Name one color as JSON."}], schema=TOY_SCHEMA).content
        results["json_schema"] = isinstance(json.loads(text).get("color"), str)
    except (ValueError, AttributeError, ProviderError):
        results["json_schema"] = False
    return results
