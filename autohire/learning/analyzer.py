from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from autohire.config import LearningConfig, ScoringConfig
from autohire.learning.store import KnowledgeBase
from autohire.utils import tokenize


class LearningAnalyzer:
    def __init__(self, config: LearningConfig) -> None:
        self.config = config

    def should_run(self, kb: KnowledgeBase) -> bool:
        n = kb.count_scored_candidates()
        if n == 0:
            return False
        return n % self.config.analyze_every_n_candidates == 0

    def build_report(self, kb: KnowledgeBase) -> dict[str, Any]:
        report: dict[str, Any] = {"generated_at": datetime.utcnow().isoformat()}
        report["round1_predictors"] = self._round1_predictors(kb)
        report["ai_patterns"] = self._ai_patterns(kb)
        report["question_differentiation"] = self._question_differentiation(kb)
        report["common_first_approach"] = self._common_first_approach(kb)
        report["most_original_candidates"] = self._most_original_candidates(kb)
        report["selenium_ratio"] = self._selenium_ratio(kb)
        return report

    def suggest_weight_updates(self, report: dict[str, Any], scoring: ScoringConfig) -> dict[str, float]:
        updates = {
            "weight_technical": scoring.weight_technical,
            "weight_answers": scoring.weight_answers,
            "weight_github": scoring.weight_github,
            "weight_consistency": scoring.weight_consistency,
            "weight_motivation": scoring.weight_motivation,
        }

        predictors = report.get("round1_predictors", {})
        if predictors.get("specificity_correlation", 0.0) > 0.35:
            updates["weight_answers"] = min(0.35, updates["weight_answers"] + 0.03)
            updates["weight_technical"] = max(0.2, updates["weight_technical"] - 0.02)
        if report.get("selenium_ratio", 0.0) > 0.35:
            updates["weight_consistency"] = min(0.25, updates["weight_consistency"] + 0.03)
        return updates

    def _round1_predictors(self, kb: KnowledgeBase) -> dict[str, Any]:
        rows = kb.query(
            """
            SELECT s.candidate_id, s.answer_quality_score, s.total_score,
                   COALESCE(MAX(CASE WHEN d.stage='engagement' AND d.action LIKE 'advance%' THEN 1 ELSE 0 END), 0) AS advanced
            FROM scores s
            LEFT JOIN decisions d ON d.candidate_id = s.candidate_id
            GROUP BY s.candidate_id, s.answer_quality_score, s.total_score
            """
        )
        if not rows:
            return {"specificity_correlation": 0.0, "summary": "No scored candidates yet."}

        high_quality = [r for r in rows if r["answer_quality_score"] >= 0.7]
        advanced_high_quality = sum(r["advanced"] for r in high_quality)
        advanced_all = sum(r["advanced"] for r in rows)
        ratio_hq = advanced_high_quality / max(1, len(high_quality))
        ratio_all = advanced_all / max(1, len(rows))
        return {
            "specificity_correlation": round(ratio_hq - ratio_all, 4),
            "high_quality_advance_rate": round(ratio_hq, 4),
            "overall_advance_rate": round(ratio_all, 4),
        }

    def _ai_patterns(self, kb: KnowledgeBase) -> dict[str, Any]:
        rows = kb.query(
            """
            SELECT i.body
            FROM inbound_messages i
            JOIN cheating_assessments c ON c.candidate_id = i.candidate_id
            WHERE c.ai_similarity_score >= 0.8
            """
        )
        ngram_counter: Counter[str] = Counter()
        for row in rows:
            tokens = tokenize(row["body"])
            trigrams = [" ".join(tokens[i : i + 3]) for i in range(max(0, len(tokens) - 2))]
            ngram_counter.update(trigrams)
        return {"top_suspect_phrases": ngram_counter.most_common(10)}

    def _question_differentiation(self, kb: KnowledgeBase) -> dict[str, Any]:
        rows = kb.query(
            """
            SELECT o.subject, i.body
            FROM outbound_messages o
            JOIN inbound_messages i ON i.thread_id = o.thread_id
            """
        )
        buckets: dict[str, list[int]] = defaultdict(list)
        for row in rows:
            subject = row["subject"] or "unknown"
            unique_tokens = len(set(tokenize(row["body"] or "")))
            buckets[subject].append(unique_tokens)

        result = {}
        for subject, values in buckets.items():
            if not values:
                continue
            result[subject] = {
                "avg_unique_tokens": round(sum(values) / len(values), 2),
                "sample_size": len(values),
            }
        return result

    def _common_first_approach(self, kb: KnowledgeBase) -> dict[str, Any]:
        rows = kb.query(
            """
            SELECT body FROM inbound_messages
            ORDER BY received_at ASC
            LIMIT 500
            """
        )
        counter: Counter[str] = Counter()
        signals = ["selenium", "playwright", "api", "scraping", "automation", "manual export", "cron"]
        for row in rows:
            low = (row["body"] or "").lower()
            for signal in signals:
                if signal in low:
                    counter[signal] += 1
        return {"top_approaches": counter.most_common(5)}

    def _most_original_candidates(self, kb: KnowledgeBase) -> list[dict[str, Any]]:
        rows = kb.query(
            """
            SELECT i.candidate_id, i.body,
                   COALESCE(c.ai_similarity_score, 0.0) AS ai_similarity
            FROM inbound_messages i
            LEFT JOIN cheating_assessments c ON c.candidate_id = i.candidate_id
            """
        )
        scored: list[tuple[str, float]] = []
        for row in rows:
            body = row["body"] or ""
            vocab = len(set(tokenize(body)))
            density = vocab / max(1, len(tokenize(body)))
            originality = (density * 0.6) + ((1 - float(row["ai_similarity"])) * 0.4)
            scored.append((row["candidate_id"], originality))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [{"candidate_id": cid, "originality_score": round(score, 4)} for cid, score in scored[:3]]

    def _selenium_ratio(self, kb: KnowledgeBase) -> float:
        rows = kb.query("SELECT body FROM inbound_messages")
        if not rows:
            return 0.0
        mention = sum(1 for row in rows if "selenium" in (row["body"] or "").lower())
        return round(mention / len(rows), 4)
