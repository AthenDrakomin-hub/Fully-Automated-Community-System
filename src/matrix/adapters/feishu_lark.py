"""纯 Python Feishu/Lark 适配器。

分层：
  - `send_raw()` 只做协议调用，不碰配额/延迟 → 由 `core.gateway.MessageGateway` 调用
  - `send_message()` 是给业务层的门面：有网关就走网关，保证唯一出站口
  - 入站：优先用官方 SDK 长连接（protobuf + ack），无 SDK 时退回 JSON webhook 解析器
"""

from __future__ import annotations

import logging
from typing import Any

from matrix.adapters.base import BaseAdapter, EventCallback
from matrix.adapters.dedupe import EventDedupe
from matrix.adapters.lark_rest import FeishuLarkRestClient, LarkRestError
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.models import AccountSpec, InboundEvent, OutboundMessage, PersonaSpec
from matrix.policy.humanize import HumanizeStrategy, SimpleRandomDelayStrategy
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)


class RateLimitBlockedError(RuntimeError):
    """兼容旧导入路径；实际抛出来自 core.gateway。"""


class FeishuLarkAdapter(BaseAdapter):
    def __init__(
        self,
        rest_client: FeishuLarkRestClient,
        humanize: HumanizeStrategy | None = None,
        rate_limiter: RateLimiter | None = None,
        persona_engine: PersonaEngine | None = None,
        proxy_pool: StickyProxyPool | None = None,
        inbound_sink=None,
    ) -> None:
        self._rest = rest_client
        self._humanize = humanize or SimpleRandomDelayStrategy(1.0, 3.0)
        self._rate_limiter = rate_limiter or RateLimiter()
        self._persona_engine = persona_engine
        self._proxy_pool = proxy_pool
        self._accounts: dict[str, AccountSpec] = {}
        self._ws_clients: dict[str, Any] = {}
        self._callbacks: list[EventCallback] = []
        self._gateway: Any = None
        self._inbound_sink = inbound_sink
        self._dedupe = EventDedupe(capacity=2000)

    # ── 装配 ────────────────────────────────────────────────────────────────
    def attach_gateway(self, gateway: Any) -> None:
        """注入唯一出站口。注入后 send_message 一律走网关。"""
        self._gateway = gateway

    @property
    def proxy_pool(self) -> StickyProxyPool | None:
        return self._proxy_pool or getattr(self._rest, "_proxies", None)

    def register_account(self, account: AccountSpec) -> None:
        self._accounts[account.account_id] = account

    def on_event(self, callback: EventCallback) -> None:
        self._callbacks.append(callback)

    # ── 生命周期 ────────────────────────────────────────────────────────────
    async def start(self) -> None:
        import asyncio

        await self._rest.start()
        loop = asyncio.get_running_loop()
        try:
            from matrix.adapters.lark_ws_sdk import LarkWSSubscriber
        except ImportError:  # pragma: no cover
            LarkWSSubscriber = None  # type: ignore[assignment]

        for account in self._accounts.values():
            if not account.enabled:
                continue
            if not (account.app_id and account.app_secret):
                logger.warning("账号 %s 缺少 app 凭据，跳过长连接", account.account_id)
                continue
            if LarkWSSubscriber is None:
                logger.error("lark-oapi 未安装，%s 无法建立长连接", account.account_id)
                continue
            sub = LarkWSSubscriber(
                account=account,
                on_event=self._dispatch_inbound,
                dedupe=self._dedupe,
                loop=loop,
            )
            sub.start()
            self._ws_clients[account.account_id] = sub

    async def stop(self) -> None:
        for sub in self._ws_clients.values():
            try:
                sub.stop()
            except Exception:  # pragma: no cover
                pass
        self._ws_clients.clear()
        await self._rest.close()

    # ── 出站 ────────────────────────────────────────────────────────────────
    async def send_raw(self, message: OutboundMessage) -> dict[str, Any]:
        """纯协议发送，不做限流/延迟/计数。仅供 MessageGateway 使用。"""
        account = self._require_account(message.account_id)
        return await self._rest.send_message(account, message)

    async def send_message(self, message: OutboundMessage) -> dict[str, Any]:
        account = self._require_account(message.account_id)
        persona = self._get_persona(account)
        if self._gateway is not None:
            return await self._gateway.send(message, persona=persona)
        # 未装配网关（单元测试/独立脚本）：保持最小可用行为，不发配额
        logger.warning("未装配 MessageGateway，直接裸发（无限流保护）")
        return await self.send_raw(message)

    async def react_emoji(
        self,
        account_id: str,
        message_id: str,
        emoji_type: str,
    ) -> dict[str, Any]:
        account = self._require_account(account_id)
        return await self._rest.react_emoji(account, message_id, emoji_type)

    # ── 入站 ────────────────────────────────────────────────────────────────
    async def _dispatch_inbound(self, event: InboundEvent) -> None:
        if not self._dedupe.first_time(event.event_id):
            logger.debug("入站重复事件已丢弃 %s", event.event_id)
            return
        if self._inbound_sink is not None:
            try:
                self._inbound_sink(event)
            except Exception:  # noqa: BLE001 - 回流落库失败不能影响主流程
                logger.warning("回流落库失败 event_id=%s", event.event_id, exc_info=True)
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


__all__ = ["FeishuLarkAdapter", "LarkRestError", "RateLimitBlockedError"]
