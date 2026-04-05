from __future__ import annotations

import unittest
from datetime import datetime

from autohire.config import AppConfig
from autohire.integration import HiringOrchestrator


class TestRunOnce(unittest.TestCase):
    def test_orchestrator_run_once(self) -> None:
        config = AppConfig()
        config.access.platform = "mock"
        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        config.learning.db_path = f"data/test_autohire_{stamp}.db"
        orchestrator = HiringOrchestrator(config)
        summary = orchestrator.run_once()
        self.assertIn("ingested", summary)
        self.assertGreaterEqual(summary["ingested"], 1)
        self.assertEqual(summary["scored"], summary["ingested"])


if __name__ == "__main__":
    unittest.main()
