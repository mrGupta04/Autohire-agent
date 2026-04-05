from __future__ import annotations

from autohire.access.base import PlatformConnector
from autohire.access.internshala_connector import InternshalaConnector
from autohire.access.mock_connector import MockConnector
from autohire.config import AccessConfig


def build_connector(config: AccessConfig) -> PlatformConnector:
    platform = config.platform.lower()
    if platform == "internshala":
        return InternshalaConnector(config=config)
    if platform == "mock":
        return MockConnector()
    raise ValueError(f"Unsupported platform: {config.platform}")
