from __future__ import annotations

import unittest

from autohire.config import ScoringConfig
from autohire.intelligence import CandidateScorer
from autohire.models import CandidateApplication


class TestScoring(unittest.TestCase):
    def test_high_signal_candidate_scores_higher(self) -> None:
        scorer = CandidateScorer(ScoringConfig())

        strong = CandidateApplication(
            candidate_id="a",
            platform="mock",
            name="Strong",
            email="a@example.com",
            phone=None,
            applied_at=None,
            experience_months=24,
            skills=["Python", "FastAPI", "SQL"],
            screening_answers={
                "q1": "I debugged a retry storm, added idempotency keys, measured failure drop from 3% to 0.4%."
            },
            github_url="https://github.com/strongdev",
            resume_text="Built backend systems and improved latency.",
        )
        weak = CandidateApplication(
            candidate_id="b",
            platform="mock",
            name="Weak",
            email="b@example.com",
            phone=None,
            applied_at=None,
            experience_months=1,
            skills=["Python"],
            screening_answers={"q1": "yes"},
            github_url=None,
            resume_text="hardworking team player",
        )

        strong_score = scorer.score_candidate(strong)
        weak_score = scorer.score_candidate(weak)

        self.assertGreater(strong_score.total_score, weak_score.total_score)
        self.assertIn(strong_score.tier, {"Fast-Track", "Standard"})


if __name__ == "__main__":
    unittest.main()
