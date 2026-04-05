from __future__ import annotations

import itertools
import re
from collections import defaultdict
from dataclasses import dataclass

from autohire.anti_cheat.embeddings import build_embedding_provider, vector_cosine
from autohire.config import AntiCheatConfig
from autohire.models import CheatingAssessment
from autohire.utils import cosine_similarity_from_counts, jaccard_similarity, token_counts, tokenize


STRUCTURE_MARKERS = [
    "first",
    "second",
    "third",
    "in conclusion",
    "overall",
    "step 1",
    "step 2",
]


@dataclass(slots=True)
class ResponseRecord:
    candidate_id: str
    question_id: str
    question_text: str
    response_text: str
    response_time_seconds: int | None = None


class AntiCheatDetector:
    def __init__(self, config: AntiCheatConfig) -> None:
        self.config = config
        self.embedding_provider = build_embedding_provider(model=self.config.embedding_model)

    def evaluate(
        self,
        record: ResponseRecord,
        candidate_reference_answer: str,
        peer_records: list[ResponseRecord],
        reference_pool: list[str] | None = None,
    ) -> CheatingAssessment:
        references = [candidate_reference_answer]
        if reference_pool:
            references.extend(reference_pool)
        ai_similarity, ai_component = self._max_ai_similarity(record.response_text, references)
        copy_ring = self._copy_ring_similarity(record, peer_records)
        timing_risk = self._timing_risk(record.response_text, record.response_time_seconds)

        evidence: list[str] = []
        strikes = 0

        if ai_similarity >= self.config.ai_similarity_threshold:
            strikes += 1
            evidence.append(
                f"AI similarity {ai_similarity:.2f} exceeded threshold {self.config.ai_similarity_threshold:.2f}."
            )
            evidence.append(
                "Strong overlap found in "
                f"lexical={ai_component['lexical']:.2f}, structure={ai_component['structure']:.2f}, "
                f"embedding={ai_component['embedding']:.2f}, stylometry={ai_component['stylometry']:.2f}."
            )
        if copy_ring >= self.config.copy_ring_similarity_threshold:
            strikes += 1
            evidence.append(
                f"Cross-candidate similarity {copy_ring:.2f} exceeded threshold {self.config.copy_ring_similarity_threshold:.2f}."
            )
        if timing_risk >= 0.75:
            strikes += 1
            evidence.append("Response speed and polish mismatch indicates possible assisted generation.")

        should_eliminate = strikes >= self.config.eliminate_strikes

        return CheatingAssessment(
            candidate_id=record.candidate_id,
            ai_similarity_score=round(ai_similarity, 4),
            copy_ring_score=round(copy_ring, 4),
            timing_risk_score=round(timing_risk, 4),
            strike_count=strikes,
            should_eliminate=should_eliminate,
            evidence=evidence,
        )

    def detect_copy_rings(
        self, records: list[ResponseRecord], threshold: float | None = None
    ) -> dict[str, list[str]]:
        threshold = threshold if threshold is not None else self.config.copy_ring_similarity_threshold
        graph: dict[str, set[str]] = defaultdict(set)

        for a, b in itertools.combinations(records, 2):
            if a.question_id != b.question_id:
                continue
            sim = self._response_similarity(a.response_text, b.response_text)
            if sim >= threshold:
                graph[a.candidate_id].add(b.candidate_id)
                graph[b.candidate_id].add(a.candidate_id)

        rings: dict[str, list[str]] = {}
        for candidate, neighbors in graph.items():
            if len(neighbors) >= 2:
                ring_members = sorted({candidate, *neighbors})
                rings[candidate] = ring_members
        return rings

    def _max_ai_similarity(self, candidate_text: str, references: list[str]) -> tuple[float, dict[str, float]]:
        best_score = 0.0
        best_components = {"lexical": 0.0, "structure": 0.0, "embedding": 0.0, "stylometry": 0.0}
        for ref in references:
            if not ref.strip():
                continue
            score, parts = self._ai_similarity(candidate_text, ref)
            if score > best_score:
                best_score = score
                best_components = parts
        return best_score, best_components

    def _ai_similarity(self, candidate_text: str, model_text: str) -> tuple[float, dict[str, float]]:
        if not candidate_text.strip() or not model_text.strip():
            return 0.0, {"lexical": 0.0, "structure": 0.0, "embedding": 0.0, "stylometry": 0.0}
        bag_sim = cosine_similarity_from_counts(token_counts(candidate_text), token_counts(model_text))
        phrase_sim = jaccard_similarity(self._phrases(candidate_text), self._phrases(model_text))
        lexical = min(1.0, (0.7 * bag_sim) + (0.3 * phrase_sim))

        sentence_sim = self._sentence_shape_similarity(candidate_text, model_text)
        marker_overlap = self._marker_overlap(candidate_text, model_text)
        structure = min(1.0, (0.65 * sentence_sim) + (0.35 * marker_overlap))

        emb = self._embedding_similarity(candidate_text, model_text)
        style = self._stylometry_similarity(candidate_text, model_text)

        # Blended ensemble: lexical + semantics + format + writing style
        total = min(1.0, (0.35 * lexical) + (0.3 * emb) + (0.2 * structure) + (0.15 * style))
        return total, {"lexical": lexical, "structure": structure, "embedding": emb, "stylometry": style}

    def _copy_ring_similarity(self, record: ResponseRecord, peers: list[ResponseRecord]) -> float:
        sims: list[float] = []
        for peer in peers:
            if peer.candidate_id == record.candidate_id:
                continue
            if peer.question_id != record.question_id:
                continue
            sims.append(self._response_similarity(record.response_text, peer.response_text))
        if not sims:
            return 0.0

        high_matches = [s for s in sims if s >= self.config.copy_ring_similarity_threshold]
        if len(high_matches) >= 2:
            return max(high_matches)
        return max(sims)

    def _response_similarity(self, a: str, b: str) -> float:
        bag = cosine_similarity_from_counts(token_counts(a), token_counts(b))
        phr = jaccard_similarity(self._phrases(a), self._phrases(b))
        emb = self._embedding_similarity(a, b)
        return min(1.0, 0.5 * bag + 0.2 * phr + 0.3 * emb)

    def _timing_risk(self, response_text: str, response_time_seconds: int | None) -> float:
        if response_time_seconds is None:
            return 0.0
        words = len(tokenize(response_text))
        polished = bool(re.search(r"\b(in conclusion|furthermore|moreover|therefore)\b", response_text.lower()))
        if response_time_seconds <= self.config.fast_reply_threshold_seconds and words >= 120 and polished:
            return 0.95
        if response_time_seconds <= self.config.fast_reply_threshold_seconds and words >= 90:
            return 0.8
        if response_time_seconds <= 300 and words >= 130:
            return 0.6
        return 0.1

    @staticmethod
    def _sentence_shape_similarity(a: str, b: str) -> float:
        a_sent = [s.strip() for s in re.split(r"[.!?]\s+", a) if s.strip()]
        b_sent = [s.strip() for s in re.split(r"[.!?]\s+", b) if s.strip()]
        if not a_sent or not b_sent:
            return 0.0
        la = [min(50, len(tokenize(s))) for s in a_sent[:6]]
        lb = [min(50, len(tokenize(s))) for s in b_sent[:6]]
        shared_len = min(len(la), len(lb))
        if shared_len == 0:
            return 0.0
        diff = sum(abs(la[i] - lb[i]) for i in range(shared_len))
        max_total = shared_len * 50
        return 1.0 - (diff / max_total)

    @staticmethod
    def _marker_overlap(a: str, b: str) -> float:
        a_low = a.lower()
        b_low = b.lower()
        a_markers = {m for m in STRUCTURE_MARKERS if m in a_low}
        b_markers = {m for m in STRUCTURE_MARKERS if m in b_low}
        if not a_markers and not b_markers:
            return 0.5
        return jaccard_similarity(a_markers, b_markers)

    @staticmethod
    def _phrases(text: str) -> set[str]:
        tokens = tokenize(text)
        return {" ".join(tokens[i : i + 3]) for i in range(max(0, len(tokens) - 2))}

    def _embedding_similarity(self, a: str, b: str) -> float:
        va = self.embedding_provider.embed(a)
        vb = self.embedding_provider.embed(b)
        return max(0.0, min(1.0, vector_cosine(va, vb)))

    @staticmethod
    def _stylometry_similarity(a: str, b: str) -> float:
        def stats(text: str) -> tuple[float, float, float]:
            tokens = tokenize(text)
            if not tokens:
                return 0.0, 0.0, 0.0
            avg_word_len = sum(len(t) for t in tokens) / len(tokens)
            punct_ratio = len(re.findall(r"[,:;.!?]", text)) / max(1, len(tokens))
            stop_ratio = sum(1 for t in tokens if t in {"the", "and", "to", "of", "in", "for", "with"}) / max(
                1, len(tokens)
            )
            return avg_word_len, punct_ratio, stop_ratio

        sa = stats(a)
        sb = stats(b)
        diffs = [abs(sa[i] - sb[i]) for i in range(3)]
        # Scale differences into [0, 1] similarity.
        score = 1.0 - min(1.0, (diffs[0] / 5.0) + (diffs[1] / 0.4) + (diffs[2] / 0.5))
        return max(0.0, score)
