"""Pure Python websockets long-connection listener for Feishu & Lark events."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable

import aiohttp
import websockets

from matrix.infra.proxy_pool import StickyProxyPool
from matrix.models import AccountSpec, InboundEvent

logger = logging.getLogger(__name__)

RawEventHandler = Callable[[InboundEvent], Awaitable[None]]


class FeishuLarkWSClient:
    """Maintains per-account WebSocket long connection with exponential backoff."""

    def __init__(
        self,
        account: AccountSpec,
        proxy_pool: StickyProxyPool,
        on_event: RawEventHandler,
        reconnect_base_sec: float = 2.0,
        reconnect_max_sec: float = 60.0,
    ) -> None:
        self.account = account
        self._proxy_pool = proxy_pool
        self._on_event = on_event
        self._reconnect_base_sec = reconnect_base_sec
        self._reconnect_max_sec = reconnect_max_sec
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(
            self._run_loop(), name=f"ws-{self.account.account_id}"
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _negotiate_ws_url(self) -> str:
        """Negotiate Feishu/Lark WebSocket endpoint URL over account's sticky proxy."""
        endpoint_url = (
            f"{self.account.region.open_base_url}{self.account.region.ws_endpoint_path}"
        )
        proxy_url = self._proxy_pool.get_proxy_url(self.account.account_id)
        payload = {
            "AppID": self.account.app_id,
            "AppSecret": self.account.app_secret,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(endpoint_url, json=payload, proxy=proxy_url) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400 or data.get("code", 0) != 0:
                    raise RuntimeError(
                        f"WS endpoint negotiation failed for {self.account.account_id}: {data}"
                    )
                ws_url = (data.get("data") or {}).get("URL")
                if not ws_url:
                    raise RuntimeError(f"Missing WS URL in response: {data}")
                return str(ws_url)

    async def _run_loop(self) -> None:
        delay = self._reconnect_base_sec
        while not self._stop_event.is_set():
            try:
                ws_url = await self._negotiate_ws_url()
                async with websockets.connect(
                    ws_url, ping_interval=30, ping_timeout=10
                ) as conn:
                    delay = self._reconnect_base_sec
                    logger.info(
                        "WS connected for account=%s region=%s",
                        self.account.account_id,
                        self.account.region.value,
                    )
                    async for raw_frame in conn:
                        if self._stop_event.is_set():
                            break
                        event = self.parse_frame(raw_frame)
                        if event is not None:
                            await self._on_event(event)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning(
                    "WS loop error for account=%s: %s (retrying in %.1fs)",
                    self.account.account_id,
                    exc,
                    delay,
                )
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    delay = min(delay * 2, self._reconnect_max_sec)

    def parse_frame(self, raw_frame: str | bytes) -> InboundEvent | None:
        """Normalize JSON event frame into InboundEvent (skeleton parser)."""
        text = raw_frame.decode("utf-8", errors="replace") if isinstance(raw_frame, bytes) else raw_frame
        try:
            payload: dict[str, Any] = json.loads(text)
        except json.JSONDecodeError:
            return None

        header = payload.get("header") or {}
        event_data = payload.get("event") or {}
        if header.get("event_type") != "im.message.receive_v1":
            return None

        message = event_data.get("message") or {}
        sender = (event_data.get("sender") or {}).get("sender_id") or {}
        raw_content = message.get("content", "{}")
        try:
            parsed_content = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
        except json.JSONDecodeError:
            parsed_content = {"text": str(raw_content)}

        mentions = message.get("mentions") or []
        is_mentioned = any(
            (m.get("id") or {}).get("open_id") == self.account.user_open_id
            for m in mentions
        )
        return InboundEvent(
            event_id=str(header.get("event_id", "")),
            account_id=self.account.account_id,
            region=self.account.region,
            chat_id=str(message.get("chat_id", "")),
            message_id=str(message.get("message_id", "")),
            sender_open_id=str(sender.get("open_id", "")),
            text=str(parsed_content.get("text", "")),
            thread_id=str(message.get("thread_id") or "root"),
            chat_type=str(message.get("chat_type", "group")),
            is_mentioned=is_mentioned,
            priority=1 if is_mentioned else 10,
            raw_payload=payload,
        )
