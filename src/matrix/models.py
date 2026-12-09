"""Core domain models for the Feishu/Lark Agent Matrix."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


class Region(str, Enum):
    """Supported Feishu / Lark platform regions."""

    FEISHU = "feishu"
    LARK = "lark"

    @property
    def open_base_url(self) -> str:
        if self is Region.FEISHU:
            return "https://open.feishu.cn"
        return "https://open.larksuite.com"

    @property
    def ws_endpoint_path(self) -> str:
        return "/callback/ws/endpoint"


@dataclass(frozen=True, slots=True)
class ProxySpec:
    """Sticky proxy configuration bound 1:1 to an account."""

    proxy_id: str
    scheme: str
    host: str
    port: int
    sticky_session_id: str
    region: Region
    username: str | None = None
    password: str | None = None
    country_code: str = ""

    def to_url(self) -> str:
        """Build proxy URL preserving static sticky session credentials."""
        auth = ""
        if self.username is not None:
            pw = self.password or ""
            auth = f"{self.username}:{pw}@"
        return f"{self.scheme}://{auth}{self.host}:{self.port}"


@dataclass(frozen=True, slots=True)
class AccountSpec:
    """Isolated real-account definition."""

    account_id: str
    region: Region
    app_id: str
    app_secret: str
    user_open_id: str
    proxy_id: str | None = None
    persona_id: str = "default_member"
    timezone: str = "Asia/Shanghai"
    locale: str = "zh-CN"
    enabled: bool = True
    # 分层与生命周期：决定这个号"能发多少、能不能发"
    tier: str = "main"  # core | main | longtail
    onboarded_at: str = ""  # ISO 日期，用于养号期判定；空表示老号，不受养号限制
    app_ref: str = ""  # 复用同一自建应用时填 app_id，空则用本账号 app_id


@dataclass(frozen=True, slots=True)
class RateLimitPolicy:
    """Per-account and per-chat rate limit & circuit breaker settings."""

    per_minute_max: int = 3
    per_hour_max: int = 25
    per_day_max: int = 120
    chat_cooldown_sec: float = 8.0
    circuit_breaker_failures: int = 3
    circuit_breaker_cooldown_sec: float = 600.0


@dataclass(frozen=True, slots=True)
class PersonaSpec:
    """Persona shared across all chats for a single account_id."""

    persona_id: str
    display_name: str
    agents_md: str
    active_start_hour: int = 9
    active_end_hour: int = 23
    min_delay_sec: float = 1.0
    max_delay_sec: float = 3.0
    reply_probability: float = 0.85
    rate_limit: RateLimitPolicy = field(default_factory=RateLimitPolicy)


@dataclass(slots=True)
class AccountProfilePaths:
    """Physical isolation directory layout under profiles/account_{id}/."""

    account_id: str
    root_dir: Path
    oauth_token_file: Path
    account_env_file: Path
    sessions_file: Path
    agent_save_dir: Path
    agent_data_dir: Path


@dataclass(slots=True)
class OAuthTokenRecord:
    """Stored User OAuth token payload for an isolated account."""

    access_token: str
    refresh_token: str
    expires_at_epoch: float
    refresh_expires_at_epoch: float = 0.0
    token_type: str = "Bearer"
    scope: str = ""
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def is_expiring_soon(self, now_epoch: float, leeway_sec: float = 120.0) -> bool:
        return now_epoch + leeway_sec >= self.expires_at_epoch


@dataclass(slots=True)
class InboundEvent:
    """Normalized incoming event from Feishu or Lark WebSocket."""

    event_id: str
    account_id: str
    region: Region
    chat_id: str
    message_id: str
    sender_open_id: str
    text: str
    thread_id: str = "root"
    chat_type: str = "group"
    is_mentioned: bool = False
    priority: int = 10
    raw_payload: dict[str, Any] = field(default_factory=dict)
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(slots=True)
class OutboundMessage:
    """Normalized outbound message request."""

    account_id: str
    chat_id: str
    text: str
    reply_to_message_id: str | None = None
    thread_id: str = "root"
    msg_type: str = "text"
    card_payload: dict[str, Any] | None = None
