from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class ChannelIdentity:
    channel: str
    value: str
    verified: bool = False


@dataclass(slots=True)
class UnifiedCandidateProfile:
    profile_id: str
    primary_candidate_id: str
    identities: list[ChannelIdentity] = field(default_factory=list)
    touchpoints: list[dict[str, Any]] = field(default_factory=list)
    status: str = "active"
    last_seen_at: datetime | None = None


class ProfileResolver:
    def __init__(self) -> None:
        self._profiles: dict[str, UnifiedCandidateProfile] = {}
        self._identity_index: dict[str, str] = {}

    def upsert_identity(self, candidate_id: str, channel: str, value: str, verified: bool = False) -> str:
        normalized = f"{channel}:{value.strip().lower()}"
        existing_profile_id = self._identity_index.get(normalized)
        if existing_profile_id:
            profile = self._profiles[existing_profile_id]
            profile.last_seen_at = datetime.utcnow()
            return existing_profile_id

        profile_id = self._profile_id(candidate_id, normalized)
        profile = self._profiles.get(profile_id)
        if profile is None:
            profile = UnifiedCandidateProfile(profile_id=profile_id, primary_candidate_id=candidate_id)
            self._profiles[profile_id] = profile
        profile.identities.append(ChannelIdentity(channel=channel, value=value, verified=verified))
        profile.last_seen_at = datetime.utcnow()
        self._identity_index[normalized] = profile_id
        return profile_id

    def add_touchpoint(self, profile_id: str, event: dict[str, Any]) -> None:
        profile = self._profiles.get(profile_id)
        if not profile:
            return
        profile.touchpoints.append(event)
        profile.last_seen_at = datetime.utcnow()

    def mark_cold(self, inactivity_days: int = 7) -> list[str]:
        now = datetime.utcnow()
        cold_profiles: list[str] = []
        for profile_id, profile in self._profiles.items():
            if not profile.last_seen_at:
                continue
            age_days = (now - profile.last_seen_at).days
            if age_days >= inactivity_days and profile.status != "cold":
                profile.status = "cold"
                cold_profiles.append(profile_id)
        return cold_profiles

    @staticmethod
    def _profile_id(candidate_id: str, identity: str) -> str:
        digest = hashlib.sha256(f"{candidate_id}|{identity}".encode("utf-8")).hexdigest()[:16]
        return f"profile_{digest}"
