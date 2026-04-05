from __future__ import annotations

import email
import imaplib
import smtplib
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid, parsedate_to_datetime
from typing import Any

from autohire.config import EmailConfig
from autohire.models import InboundMessage, OutboundMessage


class EmailGateway(ABC):
    @abstractmethod
    def send(self, outbound: OutboundMessage) -> str:
        raise NotImplementedError

    @abstractmethod
    def poll_new_messages(self) -> list[InboundMessage]:
        raise NotImplementedError


class SmtpImapGateway(EmailGateway):
    def __init__(self, config: EmailConfig) -> None:
        self.config = config

    def send(self, outbound: OutboundMessage) -> str:
        msg = EmailMessage()
        msg["From"] = self.config.from_email
        msg["To"] = outbound.to_email
        msg["Subject"] = outbound.subject
        message_id = make_msgid(domain=(self.config.from_email.split("@")[-1] if self.config.from_email else None))
        msg["Message-ID"] = message_id
        if outbound.thread_id:
            msg["In-Reply-To"] = outbound.thread_id
            msg["References"] = outbound.thread_id
        msg.set_content(outbound.body)

        with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(self.config.smtp_username, self.config.smtp_password)
            smtp.send_message(msg)
        return message_id

    def poll_new_messages(self) -> list[InboundMessage]:
        items: list[InboundMessage] = []
        with imaplib.IMAP4_SSL(self.config.imap_host) as imap:
            imap.login(self.config.imap_username, self.config.imap_password)
            imap.select("INBOX")
            status, data = imap.search(None, "UNSEEN")
            if status != "OK":
                return items
            ids = data[0].split()
            for message_id in ids:
                st, payload = imap.fetch(message_id, "(RFC822)")
                if st != "OK" or not payload or not payload[0]:
                    continue
                raw = payload[0][1]
                if not raw:
                    continue
                msg = email.message_from_bytes(raw)
                body = self._body(msg)
                thread_id = msg.get("In-Reply-To") or msg.get("References") or msg.get("Message-ID") or ""
                sender = email.utils.parseaddr(msg.get("From") or "")[1]
                dt = parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else datetime.now(timezone.utc)
                items.append(
                    InboundMessage(
                        message_id=msg.get("Message-ID", ""),
                        candidate_id="",
                        from_email=sender,
                        thread_id=thread_id,
                        received_at=dt,
                        body=body,
                        channel="email",
                    )
                )
                imap.store(message_id, "+FLAGS", "\\Seen")
        return items

    @staticmethod
    def _body(msg: Any) -> str:
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                disposition = str(part.get("Content-Disposition") or "")
                if content_type == "text/plain" and "attachment" not in disposition:
                    payload = part.get_payload(decode=True)
                    if payload:
                        return payload.decode(errors="ignore")
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode(errors="ignore")
        return ""


class ConsoleEmailGateway(EmailGateway):
    """
    Local development gateway that prints outbound messages and never polls.
    """

    def send(self, outbound: OutboundMessage) -> str:
        print(f"\n--- OUTBOUND EMAIL ({outbound.candidate_id}) ---")
        print(f"To: {outbound.to_email}")
        print(f"Subject: {outbound.subject}")
        print(outbound.body)
        return f"console-{outbound.candidate_id}-{int(datetime.now().timestamp())}"

    def poll_new_messages(self) -> list[InboundMessage]:
        return []
