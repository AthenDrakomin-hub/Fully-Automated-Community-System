"""YAML / SQLite 持久化层：账号、代理、人设、日计数。"""

from __future__ import annotations

import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from matrix.models import AccountSpec, PersonaSpec, ProxySpec, Region, RateLimitPolicy

ACCOUNTS_FILE = "accounts.yaml"
PROXIES_FILE = "proxies.yaml"


class ConfigStore:
    """账号与代理写回 config/*.yaml，人设写回 config/personas/<id>/。"""

    def __init__(self, config_dir: Path) -> None:
        self.config_dir = Path(config_dir)
        self.personas_dir = self.config_dir / "personas"
        self.personas_dir.mkdir(parents=True, exist_ok=True)

    # ── 账号 ────────────────────────────────────────────────────────────────
    def load_accounts(self) -> list[AccountSpec]:
        data = self._read_yaml(self.config_dir / ACCOUNTS_FILE) or self._read_yaml(
            self.config_dir / "accounts.example.yaml"
        )
        out: list[AccountSpec] = []
        for item in (data or {}).get("accounts", []):
            out.append(
                AccountSpec(
                    account_id=str(item["account_id"]),
                    region=Region(str(item["region"]).lower()),
                    app_id=str(item.get("app_id", "")),
                    app_secret=str(item.get("app_secret", "")),
                    user_open_id=str(item.get("user_open_id", "")),
                    proxy_id=item.get("proxy_id"),
                    persona_id=str(item.get("persona_id", "default_member")),
                    timezone=str(item.get("timezone", "Asia/Shanghai")),
                    locale=str(item.get("locale", "zh-CN")),
                    enabled=bool(item.get("enabled", True)),
                    tier=str(item.get("tier", "main")).lower(),
                    onboarded_at=str(item.get("onboarded_at", "")),
                    app_ref=str(item.get("app_ref", "")),
                )
            )
        return out

    def save_accounts(self, accounts: list[AccountSpec]) -> None:
        payload = {
            "accounts": [
                {
                    "account_id": a.account_id,
                    "region": a.region.value,
                    "app_id": a.app_id,
                    "app_secret": a.app_secret,
                    "user_open_id": a.user_open_id,
                    "proxy_id": a.proxy_id,
                    "persona_id": a.persona_id,
                    "timezone": a.timezone,
                    "locale": a.locale,
                    "enabled": a.enabled,
                    "tier": a.tier,
                    "onboarded_at": a.onboarded_at,
                    "app_ref": a.app_ref,
                }
                for a in accounts
            ]
        }
        self._write_yaml(self.config_dir / ACCOUNTS_FILE, payload)

    # ── 代理 ────────────────────────────────────────────────────────────────
    def load_proxies(self) -> list[ProxySpec]:
        data = self._read_yaml(self.config_dir / PROXIES_FILE) or self._read_yaml(
            self.config_dir / "proxies.example.yaml"
        )
        out: list[ProxySpec] = []
        for item in (data or {}).get("proxies", []):
            out.append(
                ProxySpec(
                    proxy_id=str(item["proxy_id"]),
                    scheme=str(item.get("scheme", "http")).lower(),
                    host=str(item["host"]),
                    port=int(item["port"]),
                    username=item.get("username"),
                    password=item.get("password"),
                    sticky_session_id=str(item.get("sticky_session_id", "")),
                    region=Region(str(item["region"]).lower()),
                    country_code=str(item.get("country_code", "")),
                )
            )
        return out

    def save_proxies(self, proxies: list[ProxySpec]) -> None:
        payload = {
            "proxies": [
                {
                    "proxy_id": p.proxy_id,
                    "scheme": p.scheme,
                    "host": p.host,
                    "port": p.port,
                    "username": p.username,
                    "password": p.password,
                    "sticky_session_id": p.sticky_session_id,
                    "region": p.region.value,
                    "country_code": p.country_code,
                }
                for p in proxies
            ]
        }
        self._write_yaml(self.config_dir / PROXIES_FILE, payload)

    # ── 人设 ────────────────────────────────────────────────────────────────
    def load_personas(self) -> dict[str, PersonaSpec]:
        result: dict[str, PersonaSpec] = {}
        if not self.personas_dir.exists():
            return result
        for folder in sorted(self.personas_dir.iterdir()):
            if not folder.is_dir():
                continue
            yml = folder / "persona.yaml"
            agents = folder / "AGENTS.md"
            raw: dict[str, Any] = {}
            if yml.exists():
                raw = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
            pid = str(raw.get("persona_id", folder.name))
            active = raw.get("active_hours") or {}
            hum = raw.get("humanize") or {}
            rl = raw.get("rate_limit") or {}
            result[pid] = PersonaSpec(
                persona_id=pid,
                display_name=str(raw.get("display_name", pid)),
                agents_md=agents.read_text(encoding="utf-8") if agents.exists() else "",
                active_start_hour=int(active.get("start_hour", 9)),
                active_end_hour=int(active.get("end_hour", 23)),
                min_delay_sec=float(hum.get("min_delay_sec", 1.0)),
                max_delay_sec=float(hum.get("max_delay_sec", 3.0)),
                reply_probability=float(hum.get("reply_probability", 0.85)),
                rate_limit=RateLimitPolicy(
                    per_minute_max=int(rl.get("per_minute_max", 3)),
                    per_hour_max=int(rl.get("per_hour_max", 25)),
                    per_day_max=int(rl.get("per_day_max", 120)),
                    chat_cooldown_sec=float(rl.get("chat_cooldown_sec", 8.0)),
                    circuit_breaker_failures=int(rl.get("circuit_breaker_failures", 3)),
                    circuit_breaker_cooldown_sec=float(
                        rl.get("circuit_breaker_cooldown_sec", 600.0)
                    ),
                ),
            )
        return result

    def save_persona(self, persona: PersonaSpec) -> None:
        folder = self.personas_dir / persona.persona_id
        folder.mkdir(parents=True, exist_ok=True)
        payload = {
            "persona_id": persona.persona_id,
            "display_name": persona.display_name,
            "active_hours": {
                "start_hour": persona.active_start_hour,
                "end_hour": persona.active_end_hour,
            },
            "humanize": {
                "min_delay_sec": persona.min_delay_sec,
                "max_delay_sec": persona.max_delay_sec,
                "reply_probability": persona.reply_probability,
            },
            "rate_limit": {
                "per_minute_max": persona.rate_limit.per_minute_max,
                "per_hour_max": persona.rate_limit.per_hour_max,
                "per_day_max": persona.rate_limit.per_day_max,
                "chat_cooldown_sec": persona.rate_limit.chat_cooldown_sec,
                "circuit_breaker_failures": persona.rate_limit.circuit_breaker_failures,
                "circuit_breaker_cooldown_sec": persona.rate_limit.circuit_breaker_cooldown_sec,
            },
        }
        tmp = folder / "persona.yaml.tmp"
        tmp.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
        tmp.replace(folder / "persona.yaml")
        agents_tmp = folder / "AGENTS.md.tmp"
        agents_tmp.write_text(persona.agents_md, encoding="utf-8")
        agents_tmp.replace(folder / "AGENTS.md")

    def delete_persona(self, persona_id: str) -> None:
        folder = self.personas_dir / persona_id
        if not folder.exists():
            return
        for child in folder.iterdir():
            child.unlink(missing_ok=True)
        folder.rmdir()

    # ── 私有 ────────────────────────────────────────────────────────────────
    @staticmethod
    def _read_yaml(path: Path) -> Any:
        if not path.exists():
            return None
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    @staticmethod
    def _write_yaml(path: Path, payload: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        tmp.replace(path)


class CounterStore:
    """日计数持久化：进程重启后 `今日发送/拦截` 不清零。"""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_counters (
                day    TEXT PRIMARY KEY,
                sent   INTEGER NOT NULL DEFAULT 0,
                blocked INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS message_log (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                ts      REAL NOT NULL,
                account_id TEXT,
                chat_id TEXT,
                text    TEXT NOT NULL,
                blocked INTEGER NOT NULL DEFAULT 0,
                reason  TEXT
            )
            """
        )
        self._conn.commit()

    @staticmethod
    def _today() -> str:
        return date.today().isoformat()

    def bump(self, sent: int = 0, blocked: int = 0) -> None:
        day = self._today()
        self._conn.execute(
            "INSERT INTO daily_counters(day, sent, blocked) VALUES(?,?,?) "
            "ON CONFLICT(day) DO UPDATE SET sent=sent+?, blocked=blocked+?",
            (day, sent, blocked, sent, blocked),
        )
        self._conn.commit()

    def today(self) -> tuple[int, int]:
        row = self._conn.execute(
            "SELECT sent, blocked FROM daily_counters WHERE day=?", (self._today(),)
        ).fetchone()
        return (row[0], row[1]) if row else (0, 0)

    def log_message(
        self, account_id: str | None, chat_id: str | None, text: str,
        blocked: bool = False, reason: str | None = None,
    ) -> None:
        self._conn.execute(
            "INSERT INTO message_log(ts, account_id, chat_id, text, blocked, reason) "
            "VALUES(?,?,?,?,?,?)",
            (time.time(), account_id, chat_id, text, int(blocked), reason),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
