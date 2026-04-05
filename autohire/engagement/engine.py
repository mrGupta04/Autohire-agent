from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from autohire.models import CandidateApplication, CandidateScoreBreakdown, InboundMessage, OutboundMessage
from autohire.utils import tokenize


ROUND_1_TEMPLATE = """Hi {name},

Thanks for applying. Your profile stood out because of: {personalized_reason}

Round 1 prompt:
In 150-250 words, describe one project where you made a technical decision under constraints.
Please include:
1) what options you considered
2) what failed initially
3) what you changed and why

Looking forward to your thinking process.
"""


@dataclass(slots=True)
class ConversationDecision:
    action: str
    subject: str
    body: str
    next_round: int
    reason: str


class EngagementEngine:
    def compose_round_1(self, candidate: CandidateApplication, score: CandidateScoreBreakdown) -> OutboundMessage:
        reason = self._personalized_reason(candidate, score)
        body = ROUND_1_TEMPLATE.format(name=candidate.name or "there", personalized_reason=reason)
        return OutboundMessage(
            candidate_id=candidate.candidate_id,
            to_email=candidate.email or "",
            subject="Next Step: Technical Reflection Round",
            body=body,
            thread_id=None,
            channel="email",
            metadata={"round": 1},
        )

    def handle_candidate_reply(
        self,
        candidate: CandidateApplication,
        inbound: InboundMessage,
        score: CandidateScoreBreakdown,
        round_number: int,
    ) -> ConversationDecision:
        text = inbound.body.strip()
        token_count = len(tokenize(text))
        has_code = "```" in text or bool(re.search(r"\bdef\b|\bclass\b|\bfunction\b", text.lower()))
        mentions_approach = any(
            kw in text.lower()
            for kw in ["cache", "queue", "index", "retry", "batch", "tradeoff", "complexity", "schema"]
        )
        asks_smart_question = "?" in text and any(
            k in text.lower() for k in ["tradeoff", "scale", "latency", "consistency", "architecture"]
        )

        if token_count < 40:
            return ConversationDecision(
                action="probe_depth",
                subject="Quick Follow-up: Can you go deeper?",
                body=self._vague_followup(candidate.name),
                next_round=round_number,
                reason="Candidate response was too short/vague.",
            )

        if has_code:
            code_feedback = self._code_feedback(text)
            return ConversationDecision(
                action="code_review_followup",
                subject="Round 2: Code Discussion",
                body=code_feedback,
                next_round=round_number + 1,
                reason="Candidate submitted code and should be evaluated deeper.",
            )

        if mentions_approach:
            return ConversationDecision(
                action="deep_technical_round",
                subject="Round 2: Architecture Drill",
                body=self._deeper_question(candidate.name, text),
                next_round=round_number + 1,
                reason="Candidate mentioned concrete approach; deepen evaluation.",
            )

        if asks_smart_question:
            return ConversationDecision(
                action="answer_and_advance",
                subject="Great Question + Next Round",
                body=self._smart_question_reply(candidate.name),
                next_round=round_number + 1,
                reason="Candidate asked high-quality question, likely high intent.",
            )

        return ConversationDecision(
            action="clarify",
            subject="Round 1 Clarification",
            body=self._clarification(candidate.name),
            next_round=round_number,
            reason="Response was substantial but lacked concrete decision details.",
        )

    def compose_from_decision(
        self,
        candidate: CandidateApplication,
        decision: ConversationDecision,
        thread_id: str,
    ) -> OutboundMessage:
        return OutboundMessage(
            candidate_id=candidate.candidate_id,
            to_email=candidate.email or "",
            subject=decision.subject,
            body=decision.body,
            thread_id=thread_id,
            channel="email",
            metadata={"round": decision.next_round, "action": decision.action, "reason": decision.reason},
        )

    @staticmethod
    def _personalized_reason(candidate: CandidateApplication, score: CandidateScoreBreakdown) -> str:
        if candidate.skills:
            return f"your {', '.join(candidate.skills[:3])} background and a {score.tier} initial score"
        return f"your application answers and a {score.tier} initial score"

    @staticmethod
    def _vague_followup(name: str) -> str:
        return f"""Hi {name or 'there'},

Thanks for the quick response. I need one specific example to evaluate your thinking:

Pick one bug/performance issue you personally handled.
1) what was breaking
2) how you isolated root cause
3) what metric improved after your fix

Please keep it concrete and include at least one tradeoff you considered.
"""

    @staticmethod
    def _deeper_question(name: str, candidate_text: str) -> str:
        anchor = EngagementEngine._extract_anchor(candidate_text)
        return f"""Hi {name or 'there'},

Good detail on "{anchor}". Let's go one level deeper:

If this system load increases 10x next month, what two failure points would appear first?
For each failure point:
1) detection signal
2) mitigation plan
3) what you'd postpone intentionally and why
"""

    @staticmethod
    def _smart_question_reply(name: str) -> str:
        return f"""Hi {name or 'there'},

Great question. In our process we optimize for decision quality under constraints, not perfect answers.

Next round:
Design a lightweight service that processes 5,000 events/min with retries and idempotency.
Share pseudocode + key schema choices + one tradeoff you would intentionally accept.
"""

    @staticmethod
    def _clarification(name: str) -> str:
        return f"""Hi {name or 'there'},

Thanks for sharing. Please add one concrete decision from your example:
1) what exact options you evaluated
2) why you rejected one option
3) how you validated the final choice
"""

    @staticmethod
    def _extract_anchor(text: str) -> str:
        sentence = text.strip().split(".")[0].strip()
        if not sentence:
            return "your proposed approach"
        return sentence[:90]

    @staticmethod
    def _code_feedback(text: str) -> str:
        if "```python" in text.lower():
            return """Thanks for sharing code.

I reviewed your Python snippet. Next, explain:
1) worst-case time complexity
2) one edge case your current implementation might fail
3) one test you would add immediately
"""
        return """Thanks for sharing code.

Please walk me through:
1) the core data flow
2) one bug risk in your implementation
3) how you'd test it before production
"""
