from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class CandidateApplication:
    candidate_id: str
    platform: str
    name: str
    email: str | None
    phone: str | None
    applied_at: datetime | None
    experience_months: int | None
    skills: list[str]
    screening_answers: dict[str, str]
    github_url: str | None = None
    portfolio_url: str | None = None
    resume_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CandidateScoreBreakdown:
    candidate_id: str
    total_score: float
    tier: str
    technical_skill_score: float
    answer_quality_score: float
    github_quality_score: float
    consistency_score: float
    motivation_score: float
    penalties: dict[str, float]
    reasons: list[str]


@dataclass(slots=True)
class CandidateConversation:
    candidate_id: str
    round_number: int
    thread_id: str
    last_message_at: datetime | None
    status: str
    context_notes: list[str]


@dataclass(slots=True)
class OutboundMessage:
    candidate_id: str
    to_email: str
    subject: str
    body: str
    thread_id: str | None
    channel: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class InboundMessage:
    message_id: str
    candidate_id: str
    from_email: str
    thread_id: str
    received_at: datetime
    body: str
    channel: str


@dataclass(slots=True)
class CheatingAssessment:
    candidate_id: str
    ai_similarity_score: float
    copy_ring_score: float
    timing_risk_score: float
    strike_count: int
    should_eliminate: bool
    evidence: list[str]


@dataclass(slots=True)
class PipelineDecision:
    candidate_id: str
    stage: str
    action: str
    reason: str
    created_at: datetime

