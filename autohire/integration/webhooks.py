from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse

from autohire.config import ChannelConfig
from autohire.integration.channels import ChannelMessage, WhatsAppCloudAdapter


class WhatsAppWebhookServer:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        config: ChannelConfig,
        on_messages: Callable[[list[ChannelMessage]], None],
    ) -> None:
        self.host = host
        self.port = port
        self.config = config
        self.on_messages = on_messages
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._server:
            return
        handler = self._build_handler()
        self._server = HTTPServer((self.host, self.port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._server:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self._thread = None

    def _build_handler(self):
        config = self.config
        on_messages = self.on_messages

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                params = parse_qs(parsed.query)
                mode = (params.get("hub.mode") or [""])[0]
                token = (params.get("hub.verify_token") or [""])[0]
                challenge = (params.get("hub.challenge") or [""])[0]
                if mode == "subscribe" and token and token == config.whatsapp_webhook_verify_token:
                    body = challenge.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(403)
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                content_len = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(content_len) if content_len > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    payload = {}
                messages = WhatsAppCloudAdapter.parse_webhook(payload)
                if messages:
                    on_messages(messages)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, fmt: str, *args: object) -> None:
                return

        return Handler
