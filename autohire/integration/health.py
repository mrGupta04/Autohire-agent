from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable


@dataclass
class HealthState:
    started_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    last_orchestrator_run_at: str | None = None
    last_worker_run_at: str | None = None
    last_error: str | None = None
    queue_counts: dict[str, int] = field(
        default_factory=lambda: {"queued": 0, "retry": 0, "in_progress": 0, "done": 0, "dead": 0}
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": "ok" if not self.last_error else "degraded",
            "started_at": self.started_at,
            "last_orchestrator_run_at": self.last_orchestrator_run_at,
            "last_worker_run_at": self.last_worker_run_at,
            "last_error": self.last_error,
            "queue_counts": self.queue_counts,
        }


def build_health_handler(state_getter: Callable[[], dict[str, Any]]):
    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path not in ("/health", "/ready", "/live"):
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"not found")
                return
            payload = json.dumps(state_getter()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    return HealthHandler


class HealthServer:
    def __init__(self, host: str, port: int, state: HealthState) -> None:
        self.host = host
        self.port = port
        self.state = state
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._server:
            return
        handler_cls = build_health_handler(self.state.as_dict)
        self._server = HTTPServer((self.host, self.port), handler_cls)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._server:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self._thread = None
