from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from autohire.config import AccessConfig, ChannelConfig
from autohire.engagement.email_gateway import EmailGateway
from autohire.models import OutboundMessage


@dataclass(slots=True)
class ChannelMessage:
    channel: str
    candidate_hint: str
    body: str
    message_id: str
    thread_id: str
    direction: str
    timestamp: datetime
    metadata: dict[str, Any] = field(default_factory=dict)


class ChannelAdapter(ABC):
    @abstractmethod
    def send(self, message: ChannelMessage) -> str:
        raise NotImplementedError

    @abstractmethod
    def poll(self) -> list[ChannelMessage]:
        raise NotImplementedError


class EmailChannelAdapter(ChannelAdapter):
    def __init__(self, gateway: EmailGateway) -> None:
        self.gateway = gateway

    def send(self, message: ChannelMessage) -> str:
        to_email = (message.metadata.get("to_email") or message.candidate_hint or "").strip()
        outbound = OutboundMessage(
            candidate_id=str(message.metadata.get("candidate_id", "")),
            to_email=to_email,
            subject=str(message.metadata.get("subject", "Interview Update")),
            body=message.body,
            thread_id=message.thread_id or None,
            channel="email",
            metadata=message.metadata,
        )
        return self.gateway.send(outbound)

    def poll(self) -> list[ChannelMessage]:
        items = self.gateway.poll_new_messages()
        results: list[ChannelMessage] = []
        for item in items:
            results.append(
                ChannelMessage(
                    channel="email",
                    candidate_hint=item.from_email,
                    body=item.body,
                    message_id=item.message_id,
                    thread_id=item.thread_id,
                    direction="inbound",
                    timestamp=item.received_at,
                    metadata={"from_email": item.from_email},
                )
            )
        return results


class InternshalaChatAdapter(ChannelAdapter):
    """
    Playwright-based chat transport for authorized sessions.

    Uses a pre-captured storage state to avoid credential handling in this adapter.
    If anti-bot checks challenge the session, operations fail closed.
    """

    def __init__(self, access: AccessConfig) -> None:
        self.access = access

    def send(self, message: ChannelMessage) -> str:
        self._require_storage_state()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright not installed; cannot use Internshala chat adapter.") from exc

        thread_hint = message.thread_id or message.candidate_hint
        if not thread_hint:
            raise ValueError("Internshala chat send requires thread_id or candidate_hint.")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.access.headless)
            context = browser.new_context(storage_state=self.access.internshala_storage_state_path)
            page = context.new_page()
            page.goto(self.access.internshala_chat_url, wait_until="domcontentloaded", timeout=45000)
            self._open_thread(page, thread_hint)
            self._send_text(page, message.body)
            context.close()
            browser.close()
        return f"internshala-{thread_hint}-{int(datetime.utcnow().timestamp())}"

    def poll(self) -> list[ChannelMessage]:
        self._require_storage_state()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright not installed; cannot use Internshala chat adapter.") from exc

        found: list[ChannelMessage] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.access.headless)
            context = browser.new_context(storage_state=self.access.internshala_storage_state_path)
            page = context.new_page()
            page.goto(self.access.internshala_chat_url, wait_until="domcontentloaded", timeout=45000)
            rows = page.evaluate(
                """
() => {
  const out = [];
  const nodes = Array.from(document.querySelectorAll('[data-thread-id], .message-row, .chat-item'));
  for (const node of nodes.slice(0, 50)) {
    const text = (node.innerText || '').trim();
    if (!text) continue;
    const threadId = node.getAttribute('data-thread-id') || '';
    out.push({
      thread_id: threadId,
      body: text,
      message_id: (node.getAttribute('data-message-id') || `${threadId}-${Date.now()}`),
      candidate_hint: (node.getAttribute('data-candidate-id') || threadId),
    });
  }
  return out;
}
"""
            )
            for row in rows:
                found.append(
                    ChannelMessage(
                        channel="internshala_chat",
                        candidate_hint=row.get("candidate_hint", ""),
                        body=row.get("body", ""),
                        message_id=row.get("message_id", ""),
                        thread_id=row.get("thread_id", ""),
                        direction="inbound",
                        timestamp=datetime.utcnow(),
                        metadata={},
                    )
                )
            context.close()
            browser.close()
        return found

    def _require_storage_state(self) -> None:
        state = Path(self.access.internshala_storage_state_path)
        if not state.exists():
            raise RuntimeError(
                "Missing Internshala storage state file. Export authenticated state first and set INTERNSHALA_STORAGE_STATE_PATH."
            )

    @staticmethod
    def _open_thread(page: Any, thread_hint: str) -> None:
        selectors = [
            f'[data-thread-id="{thread_hint}"]',
            f'[data-candidate-id="{thread_hint}"]',
            ".chat-list-item",
        ]
        for selector in selectors:
            node = page.query_selector(selector)
            if node:
                node.click()
                page.wait_for_timeout(500)
                return
        raise RuntimeError("Could not locate Internshala chat thread.")

    @staticmethod
    def _send_text(page: Any, body: str) -> None:
        boxes = ["textarea", '[contenteditable="true"]', "input[type='text']"]
        for selector in boxes:
            node = page.query_selector(selector)
            if node:
                node.fill(body)
                break
        else:
            raise RuntimeError("Could not find chat input box.")

        send_buttons = ["button[type='submit']", "button.send", "[aria-label='Send']"]
        for selector in send_buttons:
            btn = page.query_selector(selector)
            if btn:
                btn.click()
                page.wait_for_timeout(600)
                return
        raise RuntimeError("Could not find send button.")


class WhatsAppCloudAdapter(ChannelAdapter):
    """
    WhatsApp Business Cloud API adapter.

    Polling is webhook-driven; `poll()` is intentionally empty.
    """

    def __init__(self, config: ChannelConfig) -> None:
        self.config = config

    def send(self, message: ChannelMessage) -> str:
        if not self.config.whatsapp_phone_number_id or not self.config.whatsapp_access_token:
            raise RuntimeError("WhatsApp adapter missing credentials.")
        to_number = (message.metadata.get("wa_to") or message.candidate_hint or "").strip()
        if not to_number:
            raise ValueError("WhatsApp message missing target number.")

        url = (
            f"https://graph.facebook.com/{self.config.whatsapp_graph_api_version}/"
            f"{self.config.whatsapp_phone_number_id}/messages"
        )
        payload = {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "text",
            "text": {"preview_url": False, "body": message.body},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.config.whatsapp_access_token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                response_data = json.loads(res.read().decode("utf-8"))
                msg_id = ""
                if isinstance(response_data, dict):
                    messages = response_data.get("messages") or []
                    if messages and isinstance(messages, list):
                        msg_id = str(messages[0].get("id", ""))
                return msg_id or f"wa-{to_number}-{int(datetime.utcnow().timestamp())}"
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"WhatsApp API error {exc.code}: {body}") from exc

    def poll(self) -> list[ChannelMessage]:
        return []

    @staticmethod
    def parse_webhook(payload: dict[str, Any]) -> list[ChannelMessage]:
        out: list[ChannelMessage] = []
        entries = payload.get("entry") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            return out
        for entry in entries:
            changes = entry.get("changes") if isinstance(entry, dict) else None
            if not isinstance(changes, list):
                continue
            for change in changes:
                value = change.get("value") if isinstance(change, dict) else None
                if not isinstance(value, dict):
                    continue
                messages = value.get("messages")
                if not isinstance(messages, list):
                    continue
                for msg in messages:
                    text_obj = msg.get("text", {})
                    body = text_obj.get("body", "") if isinstance(text_obj, dict) else ""
                    out.append(
                        ChannelMessage(
                            channel="whatsapp",
                            candidate_hint=str(msg.get("from", "")),
                            body=body,
                            message_id=str(msg.get("id", "")),
                            thread_id=str(msg.get("context", {}).get("id", "")) if isinstance(msg.get("context"), dict) else "",
                            direction="inbound",
                            timestamp=datetime.utcnow(),
                            metadata={"raw": msg},
                        )
                    )
        return out


class MultiChannelHub:
    def __init__(self) -> None:
        self.adapters: dict[str, ChannelAdapter] = {}

    def register(self, channel: str, adapter: ChannelAdapter) -> None:
        self.adapters[channel] = adapter

    def send(self, message: ChannelMessage) -> str:
        adapter = self.adapters.get(message.channel)
        if not adapter:
            raise RuntimeError(f"No adapter registered for channel: {message.channel}")
        return adapter.send(message)

    def poll_all(self) -> list[ChannelMessage]:
        all_items: list[ChannelMessage] = []
        for adapter in self.adapters.values():
            all_items.extend(adapter.poll())
        return all_items
