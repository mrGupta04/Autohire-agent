from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from autohire.config import WorkerConfig
from autohire.integration.channels import ChannelMessage, MultiChannelHub
from autohire.learning.store import KnowledgeBase
from autohire.models import OutboundMessage


logger = logging.getLogger("autohire.worker")


class QueueWorker:
    def __init__(self, kb: KnowledgeBase, hub: MultiChannelHub, config: WorkerConfig) -> None:
        self.kb = kb
        self.hub = hub
        self.config = config

    def process_once(self) -> dict[str, int]:
        rows = self.kb.claim_jobs(limit=self.config.queue_batch_size)
        stats = {"claimed": len(rows), "done": 0, "retry": 0, "dead": 0}
        for row in rows:
            job_id = int(row["id"])
            job_type = str(row["job_type"])
            payload = self._parse_payload(str(row["payload_json"]))
            try:
                self._dispatch(job_type, payload)
                self.kb.mark_job_done(job_id)
                stats["done"] += 1
            except Exception as exc:
                if int(row["attempt_count"]) + 1 >= int(row["max_attempts"]):
                    self.kb.mark_job_dead(job_id, str(exc))
                    stats["dead"] += 1
                else:
                    self.kb.mark_job_retry(job_id, str(exc), self.config.retry_backoff_seconds)
                    stats["retry"] += 1
                logger.exception("queue_job_failed id=%s type=%s", job_id, job_type)
        return stats

    def enqueue_send(
        self,
        *,
        channel: str,
        candidate_id: str,
        candidate_hint: str,
        body: str,
        subject: str = "",
        thread_id: str = "",
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> int:
        payload = {
            "channel": channel,
            "candidate_id": candidate_id,
            "candidate_hint": candidate_hint,
            "body": body,
            "subject": subject,
            "thread_id": thread_id,
            "metadata": metadata or {},
        }
        return self.kb.enqueue_job(
            job_type="send_message",
            payload=payload,
            idempotency_key=idempotency_key,
            max_attempts=self.config.max_send_retries,
        )

    def _dispatch(self, job_type: str, payload: dict[str, Any]) -> None:
        if job_type == "send_message":
            self._handle_send_message(payload)
            return
        raise RuntimeError(f"Unknown job type: {job_type}")

    def _handle_send_message(self, payload: dict[str, Any]) -> None:
        channel = str(payload.get("channel", "email"))
        metadata = dict(payload.get("metadata") or {})
        metadata.setdefault("candidate_id", str(payload.get("candidate_id", "")))
        metadata.setdefault("subject", str(payload.get("subject", "")))
        metadata.setdefault("to_email", str(payload.get("candidate_hint", "")))
        msg = ChannelMessage(
            channel=channel,
            candidate_hint=str(payload.get("candidate_hint", "")),
            body=str(payload.get("body", "")),
            message_id=f"queued-{int(datetime.utcnow().timestamp())}",
            thread_id=str(payload.get("thread_id", "")),
            direction="outbound",
            timestamp=datetime.utcnow(),
            metadata=metadata,
        )
        thread_or_msg_id = self.hub.send(msg)
        self.kb.insert_outbound_message(
            OutboundMessage(
                candidate_id=str(payload.get("candidate_id", "")),
                to_email=str(payload.get("candidate_hint", "")),
                subject=str(payload.get("subject", "")),
                body=str(payload.get("body", "")),
                thread_id=thread_or_msg_id,
                channel=channel,
                metadata=metadata,
            )
        )

    @staticmethod
    def _parse_payload(payload_json: str) -> dict[str, Any]:
        try:
            raw = json.loads(payload_json)
            if isinstance(raw, dict):
                return raw
        except json.JSONDecodeError:
            pass
        return {}
