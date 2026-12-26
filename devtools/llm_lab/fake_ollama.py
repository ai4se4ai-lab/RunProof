"""A tiny loopback server that speaks enough of Ollama's API to test the client and its failure handling."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL = {"name": "toy:1b", "digest": "0" * 64, "size": 1}
SHOW = {
    "details": {"quantization_level": "Q4_0", "parameter_size": "1B", "family": "toy"},
    "model_info": {"toy.context_length": 4096},
    "capabilities": ["completion", "tools"],
}


def message(content: str = "", calls: list[tuple[str, Any]] = (), **extra: Any) -> dict[str, Any]:
    """A chat response with counters. Pass ``counters=False`` to leave them out."""
    body: dict[str, Any] = {
        "model": "toy:1b",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": "stop",
    }
    if calls:
        body["message"]["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in calls]
    if extra.pop("counters", True):
        body |= {"prompt_eval_count": 100, "eval_count": 10, "total_duration": 5_000_000}
    return body | extra


class FakeOllama:
    """``script`` items are JSON bodies, raw bytes, or (status, body, headers) tuples. ``delay`` is in seconds."""

    def __init__(self, script: list[Any] = (), *, models: list[dict] | None = None, show: dict | None = None,
                 delay: float = 0) -> None:  # fmt: skip
        self.script, self.requests = list(script), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def reply(self, body: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/api/version":
                    self.reply({"version": "0.0-fake"})
                else:
                    self.reply({"models": [MODEL] if models is None else models})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    return self.reply(SHOW if show is None else show)
                outer.requests.append(body)
                time.sleep(delay)
                item = outer.script.pop(0) if outer.script else (500, {"error": "script exhausted"}, {})
                try:
                    if isinstance(item, tuple):
                        self.reply(item[1], item[0], item[2])
                    else:
                        self.reply(item(body) if callable(item) else item)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the client gave up first, which is what a timeout test wants

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]

    def __enter__(self) -> FakeOllama:
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
