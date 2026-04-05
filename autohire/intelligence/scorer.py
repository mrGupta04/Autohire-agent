from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict
from pathlib import Path

from autohire.config import ScoringConfig
from autohire.models import CandidateApplication, CandidateScoreBreakdown
from autohire.utils import normalize_text, tokenize


TECH_SKILL_WEIGHTS = {
    "python": 0.15,
    "javascript": 0.1,
    "typescript": 0.08,
    "react": 0.08,
    "node": 0.08,
    "sql": 0.1,
    "postgres": 0.06,
    "django": 0.08,
    "flask": 0.06,
    "fastapi": 0.08,
    "docker": 0.07,
    "aws": 0.08,
    "system design": 0.08,
    "testing": 0.08,
}

AI_FINGERPRINTS = [
    "i'd be happy to help",
    "here's a comprehensive overview",
    "in today's rapidly evolving landscape",
    "let's dive in",
    "as an ai language model",
    "in conclusion",
    "firstly",
    "secondly",
    "lastly",
]

MOTIVATION_POSITIVE = [
    "ownership",
    "long term",
    "build",
    "iterate",
    "learn fast",
    "customer",
    "ship",
    "accountability",
    "5 years",
    "career",
]

GENERIC_NEGATIVE = [
    "hardworking",
    "quick learner",
    "team player",
    "passionate",
    "self motivated",
]

HINDI_ROMAN_SIGNALS = [
    "samjha",
    "karunga",
    "karungi",
    "kyunki",
    "kaam",
    "sahi",
    "jaldi",
    "mehnat",
]


class CandidateScorer:
    def __init__(self, config: ScoringConfig) -> None:
        self.config = config

    def rank_candidates(self, applicants: list[CandidateApplication]) -> list[CandidateScoreBreakdown]:
        scored = [self.score_candidate(candidate) for candidate in applicants]
        scored.sort(key=lambda x: x.total_score, reverse=True)
        return scored

    def score_candidate(self, candidate: CandidateApplication) -> CandidateScoreBreakdown:
        technical_score = self._technical_score(candidate)
        answer_quality_score = self._answer_quality_score(candidate)
        github_score, github_reasons, github_penalties = self._github_quality(candidate)
        consistency_score = self._consistency_score(candidate)
        motivation_score = self._motivation_score(candidate)

        penalties: dict[str, float] = {}
        reasons: list[str] = []

        penalties.update(github_penalties)
        reasons.extend(github_reasons)

        ai_penalty = self._ai_fingerprint_penalty(candidate)
        if ai_penalty > 0:
            penalties["ai_fingerprint_penalty"] = ai_penalty
            reasons.append("Contains repeated generic LLM-style phrasing.")

        weak_answer_penalty = self._weak_answer_penalty(candidate)
        if weak_answer_penalty > 0:
            penalties["weak_answer_penalty"] = weak_answer_penalty
            reasons.append("Answers are too short or fail to address questions directly.")

        total = (
            technical_score * self.config.weight_technical
            + answer_quality_score * self.config.weight_answers
            + github_score * self.config.weight_github
            + consistency_score * self.config.weight_consistency
            + motivation_score * self.config.weight_motivation
        )
        total -= sum(penalties.values())
        total = max(0.0, min(1.0, total))

        tier = self._tier(total)
        if total >= 0.8:
            reasons.append("High signal candidate with strong builder indicators.")
        elif total <= 0.35:
            reasons.append("Low-signal profile based on available application evidence.")

        return CandidateScoreBreakdown(
            candidate_id=candidate.candidate_id,
            total_score=round(total, 4),
            tier=tier,
            technical_skill_score=round(technical_score, 4),
            answer_quality_score=round(answer_quality_score, 4),
            github_quality_score=round(github_score, 4),
            consistency_score=round(consistency_score, 4),
            motivation_score=round(motivation_score, 4),
            penalties={k: round(v, 4) for k, v in penalties.items()},
            reasons=reasons,
        )

    def export_ranked_csv(
        self,
        scored: list[CandidateScoreBreakdown],
        output_path: str = "data/ranked_candidates.csv",
    ) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "candidate_id",
                    "total_score",
                    "tier",
                    "technical_skill_score",
                    "answer_quality_score",
                    "github_quality_score",
                    "consistency_score",
                    "motivation_score",
                    "penalties_json",
                    "reasons_json",
                ],
            )
            writer.writeheader()
            for item in scored:
                row = asdict(item)
                row["penalties_json"] = json.dumps(item.penalties, ensure_ascii=False)
                row["reasons_json"] = json.dumps(item.reasons, ensure_ascii=False)
                for key in list(row):
                    if key.endswith("_json") or key in writer.fieldnames:
                        continue
                    if key not in writer.fieldnames:
                        row.pop(key, None)
                writer.writerow(row)
        return path

    def _technical_score(self, candidate: CandidateApplication) -> float:
        skills_text = " ".join(candidate.skills + [candidate.resume_text])
        normalized = normalize_text(skills_text)
        matched_weight = 0.0
        for skill, weight in TECH_SKILL_WEIGHTS.items():
            if skill in normalized:
                matched_weight += weight
        coverage = matched_weight / 0.45
        breadth_bonus = min(0.2, len(candidate.skills) / 12.0)
        score = 0.2 + coverage + breadth_bonus
        return min(1.0, max(0.0, score))

    def _answer_quality_score(self, candidate: CandidateApplication) -> float:
        if not candidate.screening_answers:
            return 0.15
        total = 0.0
        for question, answer in candidate.screening_answers.items():
            q_tokens = set(tokenize(question))
            a_tokens = tokenize(answer)
            if not a_tokens:
                continue

            base = 0.2
            length_bonus = min(0.35, len(a_tokens) / 120.0)
            overlap = len(q_tokens & set(a_tokens))
            relevance_bonus = min(0.25, overlap / 8.0)
            specificity_bonus = 0.0
            if re.search(r"\b\d+\b", answer):
                specificity_bonus += 0.1
            if any(t in answer.lower() for t in ["because", "tradeoff", "failed", "debug"]):
                specificity_bonus += 0.1
            if any(signal in answer.lower() for signal in HINDI_ROMAN_SIGNALS):
                specificity_bonus += 0.05

            total += min(1.0, base + length_bonus + relevance_bonus + specificity_bonus)

        return min(1.0, total / max(1, len(candidate.screening_answers)))

    def _github_quality(self, candidate: CandidateApplication) -> tuple[float, list[str], dict[str, float]]:
        reasons: list[str] = []
        penalties: dict[str, float] = {}
        url = (candidate.github_url or "").strip()
        if not url:
            penalties["missing_github"] = 0.08
            reasons.append("No GitHub profile provided.")
            return 0.25, reasons, penalties

        if "github.com" not in url.lower():
            penalties["fake_github"] = 0.25
            reasons.append("Provided GitHub link does not appear to be a valid GitHub URL.")
            return 0.0, reasons, penalties

        path = url.rstrip("/").split("/")
        if len(path) < 4:
            penalties["empty_github_path"] = 0.12
            reasons.append("GitHub profile URL looks incomplete.")
            return 0.25, reasons, penalties

        username = path[-1]
        if username.lower() in {"github", "home", "explore", "topics"}:
            penalties["invalid_github_username"] = 0.18
            reasons.append("GitHub URL points to a generic GitHub page, not a user profile.")
            return 0.1, reasons, penalties

        resume = normalize_text(candidate.resume_text)
        mention_bonus = 0.18 if "github" in resume or "open source" in resume else 0.08
        return min(1.0, 0.55 + mention_bonus), reasons, penalties

    def _consistency_score(self, candidate: CandidateApplication) -> float:
        combined_answers = " ".join(candidate.screening_answers.values())
        skill_tokens = set(tokenize(" ".join(candidate.skills)))
        answer_tokens = set(tokenize(combined_answers))
        resume_tokens = set(tokenize(candidate.resume_text))
        overlap_1 = len(skill_tokens & answer_tokens) / max(1, len(skill_tokens))
        overlap_2 = len(skill_tokens & resume_tokens) / max(1, len(skill_tokens))
        return min(1.0, 0.4 + (overlap_1 + overlap_2) / 2.0)

    def _motivation_score(self, candidate: CandidateApplication) -> float:
        text = normalize_text(candidate.resume_text + " " + " ".join(candidate.screening_answers.values()))
        positive_hits = sum(1 for p in MOTIVATION_POSITIVE if p in text)
        negative_hits = sum(1 for n in GENERIC_NEGATIVE if n in text)
        experience = candidate.experience_months or 0
        exp_component = min(0.2, experience / 240.0)
        raw = 0.35 + min(0.45, positive_hits * 0.08) + exp_component - min(0.25, negative_hits * 0.05)
        return max(0.0, min(1.0, raw))

    def _ai_fingerprint_penalty(self, candidate: CandidateApplication) -> float:
        text = normalize_text(" ".join(candidate.screening_answers.values()))
        hits = sum(1 for marker in AI_FINGERPRINTS if marker in text)
        return min(0.28, hits * 0.06)

    def _weak_answer_penalty(self, candidate: CandidateApplication) -> float:
        if not candidate.screening_answers:
            return 0.2
        low_quality_answers = 0
        for answer in candidate.screening_answers.values():
            tokens = tokenize(answer)
            specific = bool(
                re.search(r"\b\d+(?:\.\d+)?%?\b", answer)
                or re.search(
                    r"\b(because|example|tradeoff|built|build|debug|debugged|measured|metric|latency|throughput)\b",
                    answer.lower(),
                )
            )
            if len(tokens) <= 2:
                low_quality_answers += 1
                continue
            if len(tokens) < 12 and not specific:
                low_quality_answers += 1
                continue
            if len(tokens) < 25 and not specific:
                low_quality_answers += 1
        ratio = low_quality_answers / max(1, len(candidate.screening_answers))
        return min(0.22, ratio * 0.18)

    @staticmethod
    def _tier(total_score: float) -> str:
        if total_score >= 0.8:
            return "Fast-Track"
        if total_score >= 0.6:
            return "Standard"
        if total_score >= 0.4:
            return "Review"
        return "Reject"
