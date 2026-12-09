"""Native directory & configuration isolation mirroring LARKSUITE_CLI_CONFIG_DIR."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from matrix.models import AccountProfilePaths, AccountSpec, ProxySpec, Region


class ConfigManager:
    """Manages accounts, proxies, and isolated profiles/account_{id}/ directories."""

    def __init__(
        self,
        workspace_root: Path,
        profiles_dir: Path | None = None,
        config_dir: Path | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.profiles_dir = (
            Path(profiles_dir).resolve()
            if profiles_dir is not None
            else self.workspace_root / "profiles"
        )
        self.config_dir = (
            Path(config_dir).resolve()
            if config_dir is not None
            else self.workspace_root / "config"
        )
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

    def get_profile_paths(self, account_id: str) -> AccountProfilePaths:
        """Return (and ensure) isolated directories for a specific account."""
        safe_id = self._sanitize_id(account_id)
        root = (self.profiles_dir / f"account_{safe_id}").resolve()
        agent_save_dir = root / "agent_save"
        agent_data_dir = root / "agent_data"
        root.mkdir(parents=True, exist_ok=True)
        agent_save_dir.mkdir(parents=True, exist_ok=True)
        agent_data_dir.mkdir(parents=True, exist_ok=True)
        return AccountProfilePaths(
            account_id=account_id,
            root_dir=root,
            oauth_token_file=root / "oauth_token.json",
            account_env_file=root / "account_env.json",
            sessions_file=root / "sessions.json",
            agent_save_dir=agent_save_dir,
            agent_data_dir=agent_data_dir,
        )

    def sync_account_env_snapshot(
        self, account: AccountSpec, proxy: ProxySpec | None
    ) -> AccountProfilePaths:
        """Persist non-secret environment isolation metadata inside profiles/account_{id}/."""
        paths = self.get_profile_paths(account.account_id)
        snapshot = {
            "account_id": account.account_id,
            "region": account.region.value,
            "open_base_url": account.region.open_base_url,
            "app_id": account.app_id,
            "user_open_id": account.user_open_id,
            "persona_id": account.persona_id,
            "timezone": account.timezone,
            "locale": account.locale,
            "proxy_id": proxy.proxy_id if proxy else None,
            "sticky_session_id": proxy.sticky_session_id if proxy else None,
            "agent_save_dir": str(paths.agent_save_dir),
            "agent_data_dir": str(paths.agent_data_dir),
        }
        self._atomic_write_json(paths.account_env_file, snapshot)
        return paths

    def load_conversation_id(self, account_id: str, chat_id: str) -> str | None:
        """Read persisted Antigravity conversation_id for (account_id, chat_id)."""
        paths = self.get_profile_paths(account_id)
        mapping = self._read_json(paths.sessions_file, default={})
        value = mapping.get(chat_id)
        return str(value) if value else None

    def save_conversation_id(
        self, account_id: str, chat_id: str, conversation_id: str
    ) -> None:
        """Persist Antigravity conversation_id inside the account's isolated profile."""
        paths = self.get_profile_paths(account_id)
        mapping = self._read_json(paths.sessions_file, default={})
        mapping[chat_id] = conversation_id
        self._atomic_write_json(paths.sessions_file, mapping)

    def load_accounts(self, filename: str = "accounts.yaml") -> list[AccountSpec]:
        """Load account definitions from YAML (falling back to accounts.example.yaml if absent)."""
        target = self._resolve_config_file(filename, "accounts.example.yaml")
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        accounts: list[AccountSpec] = []
        for item in data.get("accounts", []):
            accounts.append(
                AccountSpec(
                    account_id=str(item["account_id"]),
                    region=Region(str(item["region"]).lower()),
                    app_id=str(item["app_id"]),
                    app_secret=str(item["app_secret"]),
                    user_open_id=str(item["user_open_id"]),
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
        return accounts

    def load_proxies(self, filename: str = "proxies.yaml") -> list[ProxySpec]:
        """Load sticky proxy definitions from YAML."""
        target = self._resolve_config_file(filename, "proxies.example.yaml")
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        proxies: list[ProxySpec] = []
        for item in data.get("proxies", []):
            proxies.append(
                ProxySpec(
                    proxy_id=str(item["proxy_id"]),
                    scheme=str(item.get("scheme", "http")).lower(),
                    host=str(item["host"]),
                    port=int(item["port"]),
                    username=item.get("username"),
                    password=item.get("password"),
                    sticky_session_id=str(item["sticky_session_id"]),
                    region=Region(str(item["region"]).lower()),
                    country_code=str(item.get("country_code", "")),
                )
            )
        return proxies

    def _resolve_config_file(self, preferred: str, fallback: str) -> Path:
        preferred_path = self.config_dir / preferred
        if preferred_path.exists():
            return preferred_path
        fallback_path = self.config_dir / fallback
        if fallback_path.exists():
            return fallback_path
        raise FileNotFoundError(
            f"Neither {preferred_path} nor {fallback_path} exists."
        )

    @staticmethod
    def _sanitize_id(raw_id: str) -> str:
        cleaned = "".join(
            ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in raw_id.strip()
        )
        if not cleaned:
            raise ValueError("account_id cannot be empty.")
        return cleaned

    @staticmethod
    def _read_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _atomic_write_json(path: Path, payload: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(path)
