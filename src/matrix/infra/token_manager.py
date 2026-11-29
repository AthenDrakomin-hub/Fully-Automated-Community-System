"""Pure Python User OAuth TokenManager isolated per profiles/account_{id}/."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Awaitable, Callable

import aiohttp

from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.models import AccountSpec, OAuthTokenRecord

RefreshCallable = Callable[[AccountSpec, OAuthTokenRecord], Awaitable[OAuthTokenRecord]]


class TokenError(RuntimeError):
    """Raised when OAuth token retrieval or refresh fails."""


class TokenManager:
    """Manages User OAuth tokens inside isolated per-account profile folders."""

    def __init__(
        self,
        config_manager: ConfigManager,
        proxy_pool: StickyProxyPool | None = None,
        refresh_handler: RefreshCallable | None = None,
    ) -> None:
        self._config = config_manager
        self._proxy_pool = proxy_pool
        self._refresh_handler = refresh_handler
        self._refresh_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, account_id: str) -> asyncio.Lock:
        lock = self._refresh_locks.get(account_id)
        if lock is None:
            lock = asyncio.Lock()
            self._refresh_locks[account_id] = lock
        return lock

    def save_token(self, account_id: str, token: OAuthTokenRecord) -> None:
        """Persist token strictly inside profiles/account_{id}/oauth_token.json."""
        paths = self._config.get_profile_paths(account_id)
        payload = {
            "access_token": token.access_token,
            "refresh_token": token.refresh_token,
            "expires_at_epoch": token.expires_at_epoch,
            "refresh_expires_at_epoch": token.refresh_expires_at_epoch,
            "token_type": token.token_type,
            "scope": token.scope,
            "updated_at": token.updated_at,
        }
        tmp = paths.oauth_token_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(paths.oauth_token_file)

    def load_token(self, account_id: str) -> OAuthTokenRecord | None:
        """Load token from profiles/account_{id}/oauth_token.json."""
        paths = self._config.get_profile_paths(account_id)
        if not paths.oauth_token_file.exists():
            return None
        data = json.loads(paths.oauth_token_file.read_text(encoding="utf-8"))
        return OAuthTokenRecord(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            expires_at_epoch=float(data["expires_at_epoch"]),
            refresh_expires_at_epoch=float(data.get("refresh_expires_at_epoch", 0.0)),
            token_type=str(data.get("token_type", "Bearer")),
            scope=str(data.get("scope", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    async def get_valid_access_token(
        self,
        account: AccountSpec,
        leeway_sec: float = 120.0,
    ) -> str:
        """Return a non-expired User OAuth access_token, refreshing safely under per-account lock."""
        now = time.time()
        existing = self.load_token(account.account_id)
        if existing is None:
            raise TokenError(
                f"No OAuth token found for account '{account.account_id}'. "
                f"Expected file: {self._config.get_profile_paths(account.account_id).oauth_token_file}"
            )
        if not existing.is_expiring_soon(now, leeway_sec=leeway_sec):
            return existing.access_token

        lock = self._get_lock(account.account_id)
        async with lock:
            # Double-check after acquiring lock in case another coroutine already refreshed
            latest = self.load_token(account.account_id)
            if latest is not None and not latest.is_expiring_soon(time.time(), leeway_sec=leeway_sec):
                return latest.access_token
            current = latest or existing
            refreshed = await self._refresh_token(account, current)
            self.save_token(account.account_id, refreshed)
            return refreshed.access_token

    async def _refresh_token(
        self, account: AccountSpec, current: OAuthTokenRecord
    ) -> OAuthTokenRecord:
        if self._refresh_handler is not None:
            return await self._refresh_handler(account, current)

        proxy_url = (
            self._proxy_pool.get_proxy_url(account.account_id)
            if self._proxy_pool is not None
            else None
        )
        token_url = f"{account.region.open_base_url}/open-apis/authen/v2/oauth/token"
        body = {
            "grant_type": "refresh_token",
            "client_id": account.app_id,
            "client_secret": account.app_secret,
            "refresh_token": current.refresh_token,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(token_url, json=body, proxy=proxy_url) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400 or data.get("code", 0) != 0:
                    raise TokenError(
                        f"Failed to refresh OAuth token for '{account.account_id}': "
                        f"status={resp.status}, payload={data}"
                    )
                expires_in = float(data.get("expires_in", 7200))
                refresh_expires_in = float(data.get("refresh_token_expires_in", 2592000))
                now = time.time()
                return OAuthTokenRecord(
                    access_token=str(data["access_token"]),
                    refresh_token=str(data.get("refresh_token", current.refresh_token)),
                    expires_at_epoch=now + expires_in,
                    refresh_expires_at_epoch=now + refresh_expires_in,
                    token_type=str(data.get("token_type", "Bearer")),
                    scope=str(data.get("scope", current.scope)),
                )

    async def fetch_app_access_token(self, account: AccountSpec) -> str:
        """Obtain app_access_token (used for WS endpoint negotiation) via sticky proxy."""
        proxy_url = (
            self._proxy_pool.get_proxy_url(account.account_id)
            if self._proxy_pool is not None
            else None
        )
        url = f"{account.region.open_base_url}/open-apis/auth/v3/app_access_token/internal"
        payload = {"app_id": account.app_id, "app_secret": account.app_secret}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, proxy=proxy_url) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400 or data.get("code", 0) != 0:
                    raise TokenError(
                        f"Failed to fetch app_access_token for '{account.account_id}': {data}"
                    )
                return str(data["app_access_token"])
