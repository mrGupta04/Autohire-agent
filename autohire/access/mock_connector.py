from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from autohire.access.base import PlatformConnector
from autohire.models import CandidateApplication


class MockConnector(PlatformConnector):
    def __init__(self, csv_path: str = "data/sample_applicants.csv") -> None:
        self.csv_path = Path(csv_path)

    def fetch_applications(self) -> list[CandidateApplication]:
        applicants: list[CandidateApplication] = []
        if not self.csv_path.exists():
            return applicants

        with self.csv_path.open("r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                row = {self._norm_key(k): (v or "") for k, v in row.items()}
                applied_at: datetime | None = None
                if row.get("applied_at"):
                    try:
                        applied_at = datetime.fromisoformat(row["applied_at"])
                    except ValueError:
                        applied_at = None

                answers: dict[str, str] = {}
                raw_answers = row.get("screening_answers_json", "").strip()
                if raw_answers:
                    try:
                        loaded = json.loads(raw_answers)
                        if isinstance(loaded, dict):
                            answers = {str(k): str(v) for k, v in loaded.items()}
                    except json.JSONDecodeError:
                        answers = {"answer_1": raw_answers}

                skills = [s.strip() for s in (row.get("skills") or "").split("|") if s.strip()]
                candidate_id = row.get("candidate_id", "").strip()
                if not candidate_id:
                    candidate_id = f"mock_{abs(hash((row.get('email') or row.get('name') or 'unknown')))}"
                applicant = CandidateApplication(
                    candidate_id=candidate_id,
                    platform=row.get("platform", "mock").strip(),
                    name=row.get("name", "").strip(),
                    email=row.get("email", "").strip() or None,
                    phone=row.get("phone", "").strip() or None,
                    applied_at=applied_at,
                    experience_months=self._to_int(row.get("experience_months")),
                    skills=skills,
                    screening_answers=answers,
                    github_url=row.get("github_url", "").strip() or None,
                    portfolio_url=row.get("portfolio_url", "").strip() or None,
                    resume_text=row.get("resume_text", "").strip(),
                )
                applicants.append(applicant)

        return applicants

    @staticmethod
    def _to_int(value: str | None) -> int | None:
        if not value:
            return None
        try:
            return int(value)
        except ValueError:
            return None

    @staticmethod
    def _norm_key(key: str | None) -> str:
        return (key or "").replace("\ufeff", "").strip()
