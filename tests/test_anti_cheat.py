from __future__ import annotations

import unittest

from autohire.anti_cheat import AntiCheatDetector, ResponseRecord
from autohire.config import AntiCheatConfig


class TestAntiCheat(unittest.TestCase):
    def test_high_similarity_gets_strike(self) -> None:
        detector = AntiCheatDetector(AntiCheatConfig(ai_similarity_threshold=0.5))
        record = ResponseRecord(
            candidate_id="c1",
            question_id="q1",
            question_text="Explain tradeoffs.",
            response_text="First I would clarify constraints. Second I would compare options. In conclusion...",
            response_time_seconds=80,
        )
        reference = "First I would clarify constraints. Second I would compare options. In conclusion..."
        result = detector.evaluate(record, reference, [])
        self.assertGreaterEqual(result.strike_count, 1)

    def test_replay_pool_affects_similarity(self) -> None:
        detector = AntiCheatDetector(AntiCheatConfig(ai_similarity_threshold=0.65))
        record = ResponseRecord(
            candidate_id="c1",
            question_id="q1",
            question_text="Explain retry strategy",
            response_text="Step 1 clarify constraints. Step 2 compare queue and cron. In conclusion pick queue.",
            response_time_seconds=500,
        )
        base_ref = "I like coding."
        replay_pool = [
            "Step 1 clarify constraints. Step 2 compare queue and cron. In conclusion pick queue."
        ]
        result = detector.evaluate(record, base_ref, [], reference_pool=replay_pool)
        self.assertGreaterEqual(result.ai_similarity_score, 0.65)
        self.assertGreaterEqual(result.strike_count, 1)

    def test_copy_ring_detection(self) -> None:
        detector = AntiCheatDetector(AntiCheatConfig(copy_ring_similarity_threshold=0.4))
        records = [
            ResponseRecord("a", "q1", "Question", "I used selenium and scraped all pages fast"),
            ResponseRecord("b", "q1", "Question", "I used selenium and scraped pages very fast"),
            ResponseRecord("c", "q1", "Question", "I used selenium and scraped each page quickly"),
            ResponseRecord("d", "q1", "Question", "I designed a queue processor with retries"),
        ]
        rings = detector.detect_copy_rings(records)
        self.assertTrue(any("a" in members for members in rings.values()))


if __name__ == "__main__":
    unittest.main()
