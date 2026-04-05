from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


@dataclass(slots=True)
class AccessConfig:
    platform: str = _env("AUTOHIRE_PLATFORM", "mock")
    internshala_email: str = _env("INTERNSHALA_EMAIL")
    internshala_password: str = _env("INTERNSHALA_PASSWORD")
    internshala_login_url: str = _env("INTERNSHALA_LOGIN_URL", "https://internshala.com/employer/login")
    internshala_applications_url: str = _env(
        "INTERNSHALA_APPLICATIONS_URL",
        "https://internshala.com/employer/job/applications",
    )
    internshala_chat_url: str = _env(
        "INTERNSHALA_CHAT_URL",
        "https://internshala.com/employer/messages",
    )
    internshala_storage_state_path: str = _env("INTERNSHALA_STORAGE_STATE_PATH", "data/internshala_state.json")
    headless: bool = _env("AUTOHIRE_HEADLESS", "false").lower() == "true"
    max_pages: int = _env_int("AUTOHIRE_MAX_PAGES", 100)


@dataclass(slots=True)
class ScoringConfig:
    weight_technical: float = _env_float("WEIGHT_TECHNICAL", 0.25)
    weight_answers: float = _env_float("WEIGHT_ANSWERS", 0.25)
    weight_github: float = _env_float("WEIGHT_GITHUB", 0.2)
    weight_consistency: float = _env_float("WEIGHT_CONSISTENCY", 0.15)
    weight_motivation: float = _env_float("WEIGHT_MOTIVATION", 0.15)


@dataclass(slots=True)
class EmailConfig:
    smtp_host: str = _env("SMTP_HOST")
    smtp_port: int = _env_int("SMTP_PORT", 587)
    smtp_username: str = _env("SMTP_USERNAME")
    smtp_password: str = _env("SMTP_PASSWORD")
    imap_host: str = _env("IMAP_HOST")
    imap_username: str = _env("IMAP_USERNAME")
    imap_password: str = _env("IMAP_PASSWORD")
    from_email: str = _env("FROM_EMAIL")
    poll_interval_seconds: int = _env_int("POLL_INTERVAL_SECONDS", 180)


@dataclass(slots=True)
class AntiCheatConfig:
    ai_similarity_threshold: float = _env_float("AI_SIMILARITY_THRESHOLD", 0.8)
    copy_ring_similarity_threshold: float = _env_float("COPY_RING_SIMILARITY_THRESHOLD", 0.6)
    fast_reply_threshold_seconds: int = _env_int("FAST_REPLY_THRESHOLD_SECONDS", 120)
    eliminate_strikes: int = _env_int("ELIMINATE_STRIKES", 3)
    replay_pool_size: int = _env_int("REPLAY_POOL_SIZE", 3)
    embedding_model: str = _env("EMBEDDING_MODEL", "text-embedding-3-large")


@dataclass(slots=True)
class LearningConfig:
    db_path: str = _env("AUTOHIRE_DB_PATH", "data/autohire.db")
    analyze_every_n_candidates: int = _env_int("ANALYZE_EVERY_N_CANDIDATES", 10)


@dataclass(slots=True)
class ChannelConfig:
    enable_email: bool = _env("ENABLE_EMAIL", "true").lower() == "true"
    enable_whatsapp: bool = _env("ENABLE_WHATSAPP", "false").lower() == "true"
    enable_internshala_chat: bool = _env("ENABLE_INTERNSHALA_CHAT", "false").lower() == "true"
    whatsapp_phone_number_id: str = _env("WHATSAPP_PHONE_NUMBER_ID")
    whatsapp_access_token: str = _env("WHATSAPP_ACCESS_TOKEN")
    whatsapp_graph_api_version: str = _env("WHATSAPP_GRAPH_API_VERSION", "v20.0")
    whatsapp_webhook_verify_token: str = _env("WHATSAPP_WEBHOOK_VERIFY_TOKEN")


@dataclass(slots=True)
class WorkerConfig:
    queue_enabled: bool = _env("QUEUE_ENABLED", "true").lower() == "true"
    queue_batch_size: int = _env_int("QUEUE_BATCH_SIZE", 50)
    max_send_retries: int = _env_int("MAX_SEND_RETRIES", 4)
    retry_backoff_seconds: int = _env_int("RETRY_BACKOFF_SECONDS", 30)
    health_host: str = _env("HEALTH_HOST", "127.0.0.1")
    health_port: int = _env_int("HEALTH_PORT", 8088)
    enable_health_server: bool = _env("ENABLE_HEALTH_SERVER", "false").lower() == "true"


@dataclass(slots=True)
class AppConfig:
    access: AccessConfig = field(default_factory=AccessConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    email: EmailConfig = field(default_factory=EmailConfig)
    anti_cheat: AntiCheatConfig = field(default_factory=AntiCheatConfig)
    learning: LearningConfig = field(default_factory=LearningConfig)
    channels: ChannelConfig = field(default_factory=ChannelConfig)
    worker: WorkerConfig = field(default_factory=WorkerConfig)
