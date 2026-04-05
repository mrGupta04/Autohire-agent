from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from autohire.access import AccessError, build_connector
from autohire.anti_cheat import AntiCheatDetector, ReferenceAnswerGenerator, ReplaySimulator, ResponseRecord
from autohire.config import AppConfig
from autohire.engagement import ConsoleEmailGateway, EngagementEngine, SmtpImapGateway
from autohire.integration.channels import (
    ChannelMessage,
    EmailChannelAdapter,
    InternshalaChatAdapter,
    MultiChannelHub,
    WhatsAppCloudAdapter,
)
from autohire.integration.health import HealthServer, HealthState
from autohire.integration.worker import QueueWorker
from autohire.intelligence import CandidateScorer
from autohire.learning import KnowledgeBase, LearningAnalyzer
from autohire.models import (
    CandidateApplication,
    CandidateScoreBreakdown,
    InboundMessage,
    OutboundMessage,
    PipelineDecision,
)


logger = logging.getLogger("autohire")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class HiringOrchestrator:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.connector = build_connector(config.access)
        self.scorer = CandidateScorer(config.scoring)
        self.cheat_detector = AntiCheatDetector(config.anti_cheat)
        self.reference_generator = ReferenceAnswerGenerator()
        self.replay_simulator = ReplaySimulator()
        self.engagement = EngagementEngine()
        self.kb = KnowledgeBase(config.learning.db_path)
        self.learning_analyzer = LearningAnalyzer(config.learning)
        self.email_gateway = self._build_email_gateway()
        self.hub = self._build_channel_hub()
        self.worker = QueueWorker(self.kb, self.hub, self.config.worker)
        self._thread_to_candidate: dict[str, str] = {}
        self.health_state = HealthState()
        self.health_server = HealthServer(
            host=self.config.worker.health_host,
            port=self.config.worker.health_port,
            state=self.health_state,
        )

    def run_once(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "ingested": 0,
            "scored": 0,
            "outbound_sent": 0,
            "inbound_processed": 0,
            "eliminated": 0,
            "learning_report_created": False,
            "jobs_enqueued": 0,
            "queue_done": 0,
            "queue_retry": 0,
            "queue_dead": 0,
            "errors": [],
        }

        applicants = self._safe_fetch(summary)
        summary["ingested"] = len(applicants)
        for candidate in applicants:
            self.kb.upsert_candidate(candidate)

        scored = self.scorer.rank_candidates(applicants)
        summary["scored"] = len(scored)
        self.scorer.export_ranked_csv(scored)
        for item in scored:
            self.kb.insert_score(item)

        # Send round-1 outreach only for top tiers.
        candidate_lookup = {a.candidate_id: a for a in applicants}
        for score in scored:
            if score.tier not in {"Fast-Track", "Standard"}:
                continue
            candidate = candidate_lookup.get(score.candidate_id)
            if not candidate or not candidate.email:
                continue
            outbound = self.engagement.compose_round_1(candidate, score)
            try:
                queued = self._queue_or_send(
                    outbound=outbound,
                    channel="email",
                    candidate_hint=candidate.email,
                    idempotency_key=f"round1:{candidate.candidate_id}",
                    summary=summary,
                )
                if not queued:
                    summary["outbound_sent"] += 1
                self.kb.insert_decision(
                    PipelineDecision(
                        candidate_id=candidate.candidate_id,
                        stage="engagement",
                        action="round1_queued" if queued else "round1_sent",
                        reason=f"Tier {score.tier} candidate auto-contacted.",
                        created_at=datetime.utcnow(),
                    )
                )
            except Exception as exc:
                msg = f"outbound_send_failed:{candidate.candidate_id}:{exc}"
                summary["errors"].append(msg)
                logger.exception(msg)

        # Process queued outbound jobs.
        if self.config.worker.queue_enabled:
            q_stats = self._drain_queue(max_loops=4)
            summary["queue_done"] = q_stats["done"]
            summary["queue_retry"] = q_stats["retry"]
            summary["queue_dead"] = q_stats["dead"]
            summary["outbound_sent"] += q_stats["done"]

        # Process inbound replies.
        inbound_items = self._safe_poll(summary)
        peers_by_question: dict[str, list[ResponseRecord]] = {}
        for inbound in inbound_items:
            summary["inbound_processed"] += 1
            candidate_id = self._resolve_candidate_id(inbound)
            inbound.candidate_id = candidate_id
            self.kb.insert_inbound_message(inbound)

            question_id = "round_1"
            question_prompt = "Describe one technical decision under constraints and tradeoffs."
            candidate_reference = self.reference_generator.generate(question_prompt)
            replay_pool = self.replay_simulator.generate_pool(
                question_prompt,
                n=self.config.anti_cheat.replay_pool_size,
            )
            record = ResponseRecord(
                candidate_id=candidate_id,
                question_id=question_id,
                question_text=question_prompt,
                response_text=inbound.body,
                response_time_seconds=self._response_time_seconds(candidate_id, inbound),
            )
            peers = peers_by_question.setdefault(question_id, [])
            assessment = self.cheat_detector.evaluate(record, candidate_reference, peers, reference_pool=replay_pool)
            self.kb.insert_cheating_assessment(assessment)
            peers.append(record)

            if assessment.should_eliminate:
                summary["eliminated"] += 1
                self.kb.insert_decision(
                    PipelineDecision(
                        candidate_id=candidate_id,
                        stage="anti_cheat",
                        action="eliminate",
                        reason="3-strike anti-cheat threshold reached.",
                        created_at=datetime.utcnow(),
                    )
                )
                continue

            # Continue conversation.
            candidate = candidate_lookup.get(candidate_id) or self._load_candidate(candidate_id)
            score = next((s for s in scored if s.candidate_id == candidate_id), None) or self._load_latest_score(candidate_id)
            if not candidate or not score:
                continue
            decision = self.engagement.handle_candidate_reply(
                candidate=candidate,
                inbound=inbound,
                score=score,
                round_number=1,
            )
            response = self.engagement.compose_from_decision(candidate, decision, inbound.thread_id)
            try:
                queued = self._queue_or_send(
                    outbound=response,
                    channel=inbound.channel if inbound.channel in self.hub.adapters else "email",
                    candidate_hint=(candidate.email or inbound.from_email),
                    idempotency_key=f"followup:{candidate_id}:{inbound.message_id}",
                    summary=summary,
                )
                if not queued:
                    summary["outbound_sent"] += 1
                self.kb.insert_decision(
                    PipelineDecision(
                        candidate_id=candidate_id,
                        stage="engagement",
                        action=f"advance_{decision.action}",
                        reason=decision.reason,
                        created_at=datetime.utcnow(),
                    )
                )
            except Exception as exc:
                msg = f"followup_send_failed:{candidate_id}:{exc}"
                summary["errors"].append(msg)
                logger.exception(msg)

        if self.config.worker.queue_enabled:
            q_stats = self._drain_queue(max_loops=4)
            summary["queue_done"] += q_stats["done"]
            summary["queue_retry"] += q_stats["retry"]
            summary["queue_dead"] += q_stats["dead"]
            summary["outbound_sent"] += q_stats["done"]

        if self.learning_analyzer.should_run(self.kb):
            report = self.learning_analyzer.build_report(self.kb)
            self.kb.insert_learning_report(report)
            updated_weights = self.learning_analyzer.suggest_weight_updates(report, self.config.scoring)
            Path("data/weight_updates.json").write_text(
                json.dumps(updated_weights, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            summary["learning_report_created"] = True

        self.health_state.last_orchestrator_run_at = datetime.utcnow().isoformat()
        self.health_state.queue_counts = self.kb.queue_status_counts()
        self.health_state.last_error = summary["errors"][0] if summary["errors"] else None
        summary["ended_at"] = datetime.now(timezone.utc).isoformat()
        return summary

    def run_forever(self) -> None:
        if self.config.worker.enable_health_server:
            self.health_server.start()
            logger.info(
                "health_server_started host=%s port=%s",
                self.config.worker.health_host,
                self.config.worker.health_port,
            )
        while True:
            try:
                summary = self.run_once()
                logger.info("run_summary=%s", summary)
            except Exception as exc:
                self.health_state.last_error = str(exc)
                logger.exception("orchestrator_iteration_failed")
            time.sleep(self.config.email.poll_interval_seconds)

    def _queue_or_send(
        self,
        *,
        outbound: OutboundMessage,
        channel: str,
        candidate_hint: str,
        idempotency_key: str,
        summary: dict[str, Any],
    ) -> bool:
        if self.config.worker.queue_enabled:
            self.worker.enqueue_send(
                channel=channel,
                candidate_id=outbound.candidate_id,
                candidate_hint=candidate_hint,
                body=outbound.body,
                subject=outbound.subject,
                thread_id=outbound.thread_id or "",
                metadata=outbound.metadata,
                idempotency_key=idempotency_key,
            )
            summary["jobs_enqueued"] += 1
            return True

        msg = ChannelMessage(
            channel=channel,
            candidate_hint=candidate_hint,
            body=outbound.body,
            message_id=f"direct-{int(datetime.utcnow().timestamp())}",
            thread_id=outbound.thread_id or "",
            direction="outbound",
            timestamp=datetime.utcnow(),
            metadata={
                "candidate_id": outbound.candidate_id,
                "subject": outbound.subject,
                "to_email": candidate_hint,
                **outbound.metadata,
            },
        )
        thread = self.hub.send(msg)
        outbound.thread_id = thread
        self._thread_to_candidate[thread] = outbound.candidate_id
        self.kb.insert_outbound_message(outbound)
        return False

    def _drain_queue(self, max_loops: int = 4) -> dict[str, int]:
        total = {"claimed": 0, "done": 0, "retry": 0, "dead": 0}
        loops = 0
        while loops < max_loops:
            loops += 1
            stats = self.worker.process_once()
            for k in total:
                total[k] += stats.get(k, 0)
            if stats.get("claimed", 0) == 0:
                break
            self.health_state.last_worker_run_at = datetime.utcnow().isoformat()
        return total

    def _safe_fetch(self, summary: dict[str, Any]) -> list[Any]:
        try:
            return self.connector.fetch_applications()
        except AccessError as exc:
            summary["errors"].append(f"access_error:{exc}")
            return []
        except Exception as exc:
            summary["errors"].append(f"unexpected_access_error:{exc}")
            logger.exception("unexpected_access_error")
            return []

    def _safe_poll(self, summary: dict[str, Any]) -> list[InboundMessage]:
        try:
            raw_messages = self.hub.poll_all()
            items: list[InboundMessage] = []
            for msg in raw_messages:
                items.append(
                    InboundMessage(
                        message_id=msg.message_id,
                        candidate_id="",
                        from_email=msg.candidate_hint,
                        thread_id=msg.thread_id,
                        received_at=msg.timestamp,
                        body=msg.body,
                        channel=msg.channel,
                    )
                )
            return items
        except Exception as exc:
            summary["errors"].append(f"inbound_poll_error:{exc}")
            logger.exception("inbound_poll_error")
            return []

    def _resolve_candidate_id(self, inbound: InboundMessage) -> str:
        if inbound.thread_id and inbound.thread_id in self._thread_to_candidate:
            return self._thread_to_candidate[inbound.thread_id]
        if inbound.from_email:
            rows = self.kb.query("SELECT candidate_id FROM candidates WHERE email = ? LIMIT 1", (inbound.from_email,))
            if rows:
                return str(rows[0]["candidate_id"])
        return f"unknown_{abs(hash(inbound.message_id))}"

    def _response_time_seconds(self, candidate_id: str, inbound: InboundMessage) -> int | None:
        rows = self.kb.query(
            """
            SELECT created_at FROM outbound_messages
            WHERE candidate_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (candidate_id,),
        )
        if not rows:
            return None
        try:
            sent = datetime.fromisoformat(str(rows[0]["created_at"]))
            return int((inbound.received_at.replace(tzinfo=None) - sent).total_seconds())
        except Exception:
            return None

    def _load_candidate(self, candidate_id: str) -> CandidateApplication | None:
        rows = self.kb.query(
            """
            SELECT candidate_id, platform, name, email, phone, applied_at, experience_months,
                   skills_json, screening_answers_json, github_url, portfolio_url, resume_text, metadata_json
            FROM candidates WHERE candidate_id = ? LIMIT 1
            """,
            (candidate_id,),
        )
        if not rows:
            return None
        row = rows[0]
        skills = self._safe_json(row["skills_json"], default=[])
        answers = self._safe_json(row["screening_answers_json"], default={})
        metadata = self._safe_json(row["metadata_json"], default={})
        applied_at = None
        if row["applied_at"]:
            try:
                applied_at = datetime.fromisoformat(str(row["applied_at"]))
            except ValueError:
                applied_at = None
        return CandidateApplication(
            candidate_id=str(row["candidate_id"]),
            platform=str(row["platform"]),
            name=str(row["name"] or ""),
            email=str(row["email"] or "") or None,
            phone=str(row["phone"] or "") or None,
            applied_at=applied_at,
            experience_months=int(row["experience_months"]) if row["experience_months"] is not None else None,
            skills=skills if isinstance(skills, list) else [],
            screening_answers=answers if isinstance(answers, dict) else {},
            github_url=str(row["github_url"] or "") or None,
            portfolio_url=str(row["portfolio_url"] or "") or None,
            resume_text=str(row["resume_text"] or ""),
            metadata=metadata if isinstance(metadata, dict) else {},
        )

    def _load_latest_score(self, candidate_id: str) -> CandidateScoreBreakdown | None:
        rows = self.kb.query(
            """
            SELECT candidate_id, total_score, tier, technical_skill_score, answer_quality_score,
                   github_quality_score, consistency_score, motivation_score, penalties_json, reasons_json
            FROM scores
            WHERE candidate_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (candidate_id,),
        )
        if not rows:
            return None
        row = rows[0]
        penalties = self._safe_json(row["penalties_json"], default={})
        reasons = self._safe_json(row["reasons_json"], default=[])
        return CandidateScoreBreakdown(
            candidate_id=str(row["candidate_id"]),
            total_score=float(row["total_score"]),
            tier=str(row["tier"]),
            technical_skill_score=float(row["technical_skill_score"]),
            answer_quality_score=float(row["answer_quality_score"]),
            github_quality_score=float(row["github_quality_score"]),
            consistency_score=float(row["consistency_score"]),
            motivation_score=float(row["motivation_score"]),
            penalties=penalties if isinstance(penalties, dict) else {},
            reasons=reasons if isinstance(reasons, list) else [],
        )

    def _build_email_gateway(self):
        if self.config.email.smtp_host and self.config.email.imap_host and self.config.channels.enable_email:
            return SmtpImapGateway(self.config.email)
        return ConsoleEmailGateway()

    def _build_channel_hub(self) -> MultiChannelHub:
        hub = MultiChannelHub()
        if self.config.channels.enable_email:
            hub.register("email", EmailChannelAdapter(self.email_gateway))
        if self.config.channels.enable_whatsapp:
            hub.register("whatsapp", WhatsAppCloudAdapter(self.config.channels))
        if self.config.channels.enable_internshala_chat:
            hub.register("internshala_chat", InternshalaChatAdapter(self.config.access))
        return hub

    @staticmethod
    def _safe_json(raw: Any, default: Any) -> Any:
        if raw is None:
            return default
        try:
            parsed = json.loads(str(raw))
            return parsed
        except (TypeError, json.JSONDecodeError):
            return default
