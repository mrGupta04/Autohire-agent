from __future__ import annotations

import unittest
from datetime import datetime

from autohire.config import WorkerConfig
from autohire.integration.channels import ChannelAdapter, ChannelMessage, MultiChannelHub
from autohire.integration.worker import QueueWorker
from autohire.learning import KnowledgeBase


class _SuccessAdapter(ChannelAdapter):
    def send(self, message: ChannelMessage) -> str:
        return f"ok-{int(datetime.utcnow().timestamp())}"

    def poll(self) -> list[ChannelMessage]:
        return []


class _FailAdapter(ChannelAdapter):
    def send(self, message: ChannelMessage) -> str:
        raise RuntimeError("forced send failure")

    def poll(self) -> list[ChannelMessage]:
        return []


class TestQueueWorker(unittest.TestCase):
    def test_send_job_done(self) -> None:
        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        kb = KnowledgeBase(f"data/test_queue_worker_success_{stamp}.db")
        hub = MultiChannelHub()
        hub.register("email", _SuccessAdapter())
        worker = QueueWorker(
            kb=kb,
            hub=hub,
            config=WorkerConfig(queue_batch_size=10, max_send_retries=2, retry_backoff_seconds=1),
        )

        worker.enqueue_send(
            channel="email",
            candidate_id="c1",
            candidate_hint="c1@example.com",
            subject="Hello",
            body="Body",
            idempotency_key="k1",
        )
        stats = worker.process_once()
        self.assertEqual(stats["done"], 1)
        self.assertEqual(kb.queue_status_counts()["done"], 1)

    def test_send_job_dead(self) -> None:
        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        kb = KnowledgeBase(f"data/test_queue_worker_dead_{stamp}.db")
        hub = MultiChannelHub()
        hub.register("email", _FailAdapter())
        worker = QueueWorker(
            kb=kb,
            hub=hub,
            config=WorkerConfig(queue_batch_size=10, max_send_retries=1, retry_backoff_seconds=1),
        )

        worker.enqueue_send(
            channel="email",
            candidate_id="c2",
            candidate_hint="c2@example.com",
            subject="Hello",
            body="Body",
            idempotency_key="k2",
        )
        stats = worker.process_once()
        self.assertEqual(stats["dead"], 1)
        self.assertEqual(kb.queue_status_counts()["dead"], 1)


if __name__ == "__main__":
    unittest.main()
