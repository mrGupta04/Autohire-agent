from __future__ import annotations

from abc import ABC, abstractmethod

from autohire.models import CandidateApplication


class AccessError(RuntimeError):
    pass


class PlatformConnector(ABC):
    @abstractmethod
    def fetch_applications(self) -> list[CandidateApplication]:
        raise NotImplementedError
