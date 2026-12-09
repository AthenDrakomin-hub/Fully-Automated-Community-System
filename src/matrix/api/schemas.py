"""Pydantic 出入参模型。出参一律脱敏，绝不下发 app_secret / access_token。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Region = Literal["feishu", "lark"]
AccountStatus = Literal["online", "offline", "circuit_open", "rate_limited"]
LogLevel = Literal["INFO", "WARN", "ERROR", "DEBUG"]


# ── 账号 ────────────────────────────────────────────────────────────────────
class AccountOut(BaseModel):
    account_id: str
    region: Region
    user_open_id: str = ""
    proxy_id: str | None = None
    proxy_ip: str | None = None
    persona_id: str
    status: AccountStatus
    enabled: bool
    active_sessions: int = 0
    has_token: bool = False
    app_id_masked: str = ""


class AccountIn(BaseModel):
    """建号入参。凭据可留空：账号会落盘为「待授权」，补齐后 auth login 即可。"""

    account_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    region: Region = "feishu"
    proxy_id: str | None = None
    persona_id: str = "default_member"
    enabled: bool = True
    app_id: str = ""
    app_secret: str = ""
    user_open_id: str = ""
    timezone: str = "Asia/Shanghai"
    locale: str = "zh-CN"


class AccountPatch(BaseModel):
    region: Region | None = None
    proxy_id: str | None = None
    persona_id: str | None = None
    enabled: bool | None = None
    timezone: str | None = None
    locale: str | None = None
    app_id: str | None = None
    app_secret: str | None = None
    user_open_id: str | None = None


class ToggleIn(BaseModel):
    enabled: bool


# ── 代理 ────────────────────────────────────────────────────────────────────
class ProxyOut(BaseModel):
    proxy_id: str
    scheme: str
    host: str
    port: int
    username: str | None = None
    password: str | None = None
    sticky_session_id: str = ""
    region: Region
    country_code: str = ""
    bound_accounts: list[str] = Field(default_factory=list)
    last_checked_at: str | None = None
    last_check_ok: bool | None = None
    last_check_latency_ms: int | None = None


class ProxyIn(BaseModel):
    proxy_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    scheme: Literal["http", "https", "socks5"] = "http"
    host: str
    port: int = Field(ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    sticky_session_id: str = ""
    region: Region = "feishu"
    country_code: str = ""


class ProxyPatch(BaseModel):
    scheme: Literal["http", "https", "socks5"] | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    sticky_session_id: str | None = None
    region: Region | None = None
    country_code: str | None = None


# ── 人设 ────────────────────────────────────────────────────────────────────
class RateLimitOut(BaseModel):
    per_minute_max: int = 3
    per_hour_max: int = 25
    per_day_max: int = 120
    chat_cooldown_sec: float = 8.0
    circuit_breaker_failures: int = 3
    circuit_breaker_cooldown_sec: float = 600.0


class PersonaOut(BaseModel):
    persona_id: str
    display_name: str
    agents_md: str
    active_start_hour: int
    active_end_hour: int
    min_delay_sec: float
    max_delay_sec: float
    reply_probability: float
    rate_limit: RateLimitOut = Field(default_factory=RateLimitOut)
    in_use_by: list[str] = Field(default_factory=list)


class PersonaIn(BaseModel):
    persona_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    display_name: str = ""
    agents_md: str = ""
    active_start_hour: int = Field(default=9, ge=0, le=23)
    active_end_hour: int = Field(default=23, ge=0, le=23)
    min_delay_sec: float = Field(default=1.0, ge=0, le=120)
    max_delay_sec: float = Field(default=3.0, ge=0, le=120)
    reply_probability: float = Field(default=0.85, ge=0, le=1)
    rate_limit: RateLimitOut | None = None


class PersonaPatch(BaseModel):
    display_name: str | None = None
    agents_md: str | None = None
    active_start_hour: int | None = Field(default=None, ge=0, le=23)
    active_end_hour: int | None = Field(default=None, ge=0, le=23)
    min_delay_sec: float | None = Field(default=None, ge=0, le=120)
    max_delay_sec: float | None = Field(default=None, ge=0, le=120)
    reply_probability: float | None = Field(default=None, ge=0, le=1)
    rate_limit: RateLimitOut | None = None


# ── 其它 ────────────────────────────────────────────────────────────────────
class DashboardStats(BaseModel):
    online_accounts: int
    total_accounts: int
    messages_sent_today: int
    blocked_today: int
    active_sessions: int


class LogEntry(BaseModel):
    id: str
    ts: str
    level: LogLevel
    account_id: str | None = None
    chat_id: str | None = None
    message: str


class DeletedOut(BaseModel):
    deleted: str


class HealthOut(BaseModel):
    ok: bool
    version: str
    uptime_sec: float
    accounts: int
    active_sessions: int
