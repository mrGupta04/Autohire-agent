from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from autohire.integration.unified_profile import ProfileResolver


@dataclass(slots=True)
class ReengagementTask:
    profile_id: str
    reason: str
    message: str
    created_at: datetime


class ReengagementPlanner:
    def __init__(self, profiles: ProfileResolver) -> None:
        self.profiles = profiles

    def build_tasks(self, inactivity_days: int = 7) -> list[ReengagementTask]:
        cold = self.profiles.mark_cold(inactivity_days=inactivity_days)
        tasks: list[ReengagementTask] = []
        for profile_id in cold:
            tasks.append(
                ReengagementTask(
                    profile_id=profile_id,
                    reason=f"No activity for {inactivity_days}+ days",
                    message=(
                        "Checking back in. If you're still interested, reply with one recent project update "
                        "and we can fast-track your next round."
                    ),
                    created_at=datetime.utcnow(),
                )
            )
        return tasks
