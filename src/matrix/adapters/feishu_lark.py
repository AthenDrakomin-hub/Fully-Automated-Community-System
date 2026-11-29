"""Combined pure Python Feishu/Lark adapter with HumanizeStrategy & RateLimiter hooks."""

from __future__ import annotations

from typing import Any

from matrix.adapters.base import BaseAdapter, EventCallback
from matrix.adapters.lark_rest import FeishuLarkRestClient, LarkRestError
from matrix.adapters.lark_ws import FeishuLarkWSClient
from matrix.models import AccountSpec, InboundEvent, OutboundMessage, PersonaSpec
from matrix.policy.humanize import HumanizeStrategy, SimpleRandomDelayStrategy
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.rate_limiter import RateLimiter


class RateLimitBlockedError(RuntimeError):
    """Raised when outbound send is blocked by RateLimiter or circuit breaker."""


class FeishuLarkAdapter(BaseAdapter):
    """Pure Python WS+REST adapter enforcing humanize pacing and anti-risk limits."""

    def __init__(
        self,
        rest_client: FeishuLarkRestClient,
        humanize: HumanizeStrategy | None = None,
        rate_limiter: RateLimiter | None = None,
        persona_engine: PersonaEngine | None = None,
    ) -> None:
        self._rest = rest_client
        self._humanize = humanize or SimpleRandomDelayStrategy(1.0, 3.0)
        self._rate_limiter = rate_limiter or RateLimiter()
        self._persona_engine = persona_engine
        self._accounts: dict[str, AccountSpec] = {}
        self._ws_clients: dict[str, FeishuLarkWSClient] = {}
        self._callbacks: list[EventCallback] = []

    def register_account(self, account: AccountSpec) -> None:
        self._accounts[account.account_id] = account

    def on_event(self, callback: EventCallback) -> None:
        self._callbacks.append(callback)

    async def start(self) -> None:
        await self._rest.start()
        for account in self._accounts.values():
            if not account.enabled:
                continue
            ws = FeishuLarkWSClient(
                account=account,
                proxy_pool=self._rest._proxies,
                on_event=self._dispatch_inbound,
            )
            self._ws_clients[account.account_id] = ws
            await ws.start()

    async def stop(self) -> None:
        for ws in self._ws_clients.values():
            await ws.stop()
        self._ws_clients.clear()
        await self._rest.close()

    async def send_message(self, message: OutboundMessage) -> dict[str, Any]:
        """Apply humanize delay, check rate limiter/circuit breaker, and send via REST."""
        account = self._require_account(message.account_id)
        persona = self._get_persona(account)

        if persona is not None:
            decision = self._rate_limiter.check_and_consume(
                account.account_id, message.chat_id, persona.rate_limit
            )
            if not decision.allowed:
                raise RateLimitBlockedError(
                    f"Outbound blocked for {account.account_id}: {decision.reason} "
                    f"(retry_after={decision.retry_after_sec:.1f}s)"
                )

        # Anti-risk humanization hook (e.g. 1-3s random delay)
        await self._humanize.before_send(message, persona=persona)

        try:
            result = await self._rest.send_message(account, message)
        except LarkRestError as exc:
            if persona is not None and exc.status in (429, 403, 500, 502, 503):
                self._rate_limiter.record_failure(account.account_id, persona.rate_limit)
            raise
        else:
            self._rate_limiter.record_success(account.account_id)
            return result

    async def react_emoji(
        self,
        account_id: str,
        message_id: str,
        emoji_type: str,
    ) -> dict[str, Any]:
        account = self._require_account(account_id)
        return await self._rest.react_emoji(account, message_id, emoji_type)

    async def _dispatch_inbound(self, event: InboundEvent) -> None:
        for cb in self._callbacks:
            await cb(event)

    def _require_account(self, account_id: str) -> AccountSpec:
        account = self._accounts.get(account_id)
        if account is None:
            raise KeyError(f"Unregistered account_id: {account_id}")
        return account

    def _get_persona(self, account: AccountSpec) -> PersonaSpec | None:
        if self._persona_engine is None:
            return None
        return self._persona_engine.get_persona(account.persona_id)
