from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from autohire.models import (
    CandidateApplication,
    CandidateScoreBreakdown,
    CheatingAssessment,
    InboundMessage,
    OutboundMessage,
    PipelineDecision,
)


class KnowledgeBase:
    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._init_schema()
        except sqlite3.OperationalError:
            fallback_name = f"{self.db_path.stem}_{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}.db"
            self.db_path = self.db_path.with_name(fallback_name)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=MEMORY;")
        conn.execute("PRAGMA synchronous=OFF;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidates (
                    candidate_id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    name TEXT,
                    email TEXT,
                    phone TEXT,
                    applied_at TEXT,
                    experience_months INTEGER,
                    skills_json TEXT,
                    screening_answers_json TEXT,
                    github_url TEXT,
                    portfolio_url TEXT,
                    resume_text TEXT,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scores (
                    candidate_id TEXT NOT NULL,
                    total_score REAL NOT NULL,
                    tier TEXT NOT NULL,
                    technical_skill_score REAL NOT NULL,
                    answer_quality_score REAL NOT NULL,
                    github_quality_score REAL NOT NULL,
                    consistency_score REAL NOT NULL,
                    motivation_score REAL NOT NULL,
                    penalties_json TEXT,
                    reasons_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inbound_messages (
                    message_id TEXT PRIMARY KEY,
                    candidate_id TEXT,
                    from_email TEXT,
                    thread_id TEXT,
                    received_at TEXT,
                    body TEXT,
                    channel TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS outbound_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_id TEXT NOT NULL,
                    to_email TEXT,
                    subject TEXT,
                    body TEXT,
                    thread_id TEXT,
                    channel TEXT,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cheating_assessments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_id TEXT NOT NULL,
                    ai_similarity_score REAL,
                    copy_ring_score REAL,
                    timing_risk_score REAL,
                    strike_count INTEGER,
                    should_eliminate INTEGER,
                    evidence_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_id TEXT NOT NULL,
                    stage TEXT,
                    action TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS learning_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    idempotency_key TEXT UNIQUE,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    next_attempt_at TEXT NOT NULL,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_status_next_attempt
                    ON jobs(status, next_attempt_at);
                """
            )

    def upsert_candidate(self, candidate: CandidateApplication) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO candidates (
                    candidate_id, platform, name, email, phone, applied_at, experience_months,
                    skills_json, screening_answers_json, github_url, portfolio_url, resume_text,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(candidate_id) DO UPDATE SET
                    platform = excluded.platform,
                    name = excluded.name,
                    email = excluded.email,
                    phone = excluded.phone,
                    applied_at = excluded.applied_at,
                    experience_months = excluded.experience_months,
                    skills_json = excluded.skills_json,
                    screening_answers_json = excluded.screening_answers_json,
                    github_url = excluded.github_url,
                    portfolio_url = excluded.portfolio_url,
                    resume_text = excluded.resume_text,
                    metadata_json = excluded.metadata_json
                """,
                (
                    candidate.candidate_id,
                    candidate.platform,
                    candidate.name,
                    candidate.email,
                    candidate.phone,
                    candidate.applied_at.isoformat() if candidate.applied_at else None,
                    candidate.experience_months,
                    json.dumps(candidate.skills, ensure_ascii=False),
                    json.dumps(candidate.screening_answers, ensure_ascii=False),
                    candidate.github_url,
                    candidate.portfolio_url,
                    candidate.resume_text,
                    json.dumps(candidate.metadata, ensure_ascii=False),
                    datetime.utcnow().isoformat(),
                ),
            )

    def insert_score(self, score: CandidateScoreBreakdown) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO scores (
                    candidate_id, total_score, tier, technical_skill_score, answer_quality_score,
                    github_quality_score, consistency_score, motivation_score, penalties_json,
                    reasons_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    score.candidate_id,
                    score.total_score,
                    score.tier,
                    score.technical_skill_score,
                    score.answer_quality_score,
                    score.github_quality_score,
                    score.consistency_score,
                    score.motivation_score,
                    json.dumps(score.penalties, ensure_ascii=False),
                    json.dumps(score.reasons, ensure_ascii=False),
                    datetime.utcnow().isoformat(),
                ),
            )

    def insert_inbound_message(self, message: InboundMessage) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO inbound_messages (
                    message_id, candidate_id, from_email, thread_id, received_at, body, channel, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.message_id,
                    message.candidate_id,
                    message.from_email,
                    message.thread_id,
                    message.received_at.isoformat(),
                    message.body,
                    message.channel,
                    datetime.utcnow().isoformat(),
                ),
            )

    def insert_outbound_message(self, message: OutboundMessage) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO outbound_messages (
                    candidate_id, to_email, subject, body, thread_id, channel, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.candidate_id,
                    message.to_email,
                    message.subject,
                    message.body,
                    message.thread_id,
                    message.channel,
                    json.dumps(message.metadata, ensure_ascii=False),
                    datetime.utcnow().isoformat(),
                ),
            )

    def insert_cheating_assessment(self, assessment: CheatingAssessment) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO cheating_assessments (
                    candidate_id, ai_similarity_score, copy_ring_score, timing_risk_score, strike_count,
                    should_eliminate, evidence_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment.candidate_id,
                    assessment.ai_similarity_score,
                    assessment.copy_ring_score,
                    assessment.timing_risk_score,
                    assessment.strike_count,
                    1 if assessment.should_eliminate else 0,
                    json.dumps(assessment.evidence, ensure_ascii=False),
                    datetime.utcnow().isoformat(),
                ),
            )

    def insert_decision(self, decision: PipelineDecision) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO decisions (candidate_id, stage, action, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    decision.candidate_id,
                    decision.stage,
                    decision.action,
                    decision.reason,
                    decision.created_at.isoformat(),
                ),
            )

    def insert_learning_report(self, report: dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO learning_reports (report_json, created_at) VALUES (?, ?)
                """,
                (json.dumps(report, ensure_ascii=False), datetime.utcnow().isoformat()),
            )

    def count_scored_candidates(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(DISTINCT candidate_id) AS n FROM scores").fetchone()
            return int(row["n"] if row else 0)

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._conn() as conn:
            return list(conn.execute(sql, params).fetchall())

    def enqueue_job(
        self,
        job_type: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        max_attempts: int = 3,
        run_at: datetime | None = None,
    ) -> int:
        now = datetime.utcnow().isoformat()
        next_attempt = (run_at or datetime.utcnow()).isoformat()
        with self._conn() as conn:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT id FROM jobs WHERE idempotency_key = ? LIMIT 1",
                    (idempotency_key,),
                ).fetchone()
                if existing:
                    return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO jobs (
                    job_type, payload_json, status, idempotency_key, attempt_count,
                    max_attempts, next_attempt_at, last_error, created_at, updated_at
                ) VALUES (?, ?, 'queued', ?, 0, ?, ?, NULL, ?, ?)
                """,
                (
                    job_type,
                    json.dumps(payload, ensure_ascii=False),
                    idempotency_key,
                    max_attempts,
                    next_attempt,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def claim_jobs(self, limit: int = 20, job_type: str | None = None) -> list[sqlite3.Row]:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            if job_type:
                rows = conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE status IN ('queued', 'retry')
                      AND job_type = ?
                      AND next_attempt_at <= ?
                    ORDER BY created_at ASC
                    LIMIT ?
                    """,
                    (job_type, now, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE status IN ('queued', 'retry')
                      AND next_attempt_at <= ?
                    ORDER BY created_at ASC
                    LIMIT ?
                    """,
                    (now, limit),
                ).fetchall()
            if not rows:
                return []
            ids = [int(row["id"]) for row in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"""
                UPDATE jobs
                SET status = 'in_progress', updated_at = ?
                WHERE id IN ({placeholders})
                """,
                (now, *ids),
            )
            updated_rows = conn.execute(
                f"SELECT * FROM jobs WHERE id IN ({placeholders}) ORDER BY created_at ASC",
                tuple(ids),
            ).fetchall()
            return list(updated_rows)

    def mark_job_done(self, job_id: int) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'done', updated_at = ?
                WHERE id = ?
                """,
                (datetime.utcnow().isoformat(), job_id),
            )

    def mark_job_retry(self, job_id: int, error: str, backoff_seconds: int) -> None:
        with self._conn() as conn:
            row = conn.execute("SELECT attempt_count, max_attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return
            attempt_count = int(row["attempt_count"]) + 1
            max_attempts = int(row["max_attempts"])
            if attempt_count >= max_attempts:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'dead', attempt_count = ?, last_error = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (attempt_count, error[:1500], datetime.utcnow().isoformat(), job_id),
                )
                return
            next_attempt = datetime.utcnow().timestamp() + max(1, backoff_seconds * attempt_count)
            next_attempt_at = datetime.utcfromtimestamp(next_attempt).isoformat()
            conn.execute(
                """
                UPDATE jobs
                SET status = 'retry',
                    attempt_count = ?,
                    last_error = ?,
                    next_attempt_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (attempt_count, error[:1500], next_attempt_at, datetime.utcnow().isoformat(), job_id),
            )

    def mark_job_dead(self, job_id: int, error: str) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'dead', last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (error[:1500], datetime.utcnow().isoformat(), job_id),
            )

    def queue_status_counts(self) -> dict[str, int]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
            ).fetchall()
            out = {"queued": 0, "retry": 0, "in_progress": 0, "done": 0, "dead": 0}
            for row in rows:
                out[str(row["status"])] = int(row["n"])
            return out
