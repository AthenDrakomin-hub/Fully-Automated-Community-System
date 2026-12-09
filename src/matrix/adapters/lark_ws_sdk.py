"""飞书/Lark 长连接传输层：基于官方 lark-oapi。

为什么不用自写的 websockets 客户端：
    飞书长连接传的是 protobuf 帧（`lark_oapi.ws.pb.pbbp2_pb2.Frame`），
    且要求客户端把**同一帧**回写一份 `Response{code:200, headers[message_id]}` 作为 ack。
    纯 JSON 解析的实现在生产上收不到任何事件，也无法完成握手校验。
    SDK 内部已处理：Frame 编解码、PING/PONG 与 ClientConfig 下发、合包（sum/seq）、
    断线重连与非对称退避、ack 回写。

本模块只做三件事：把 SDK 事件转成 InboundEvent、按 event_id 去重、把回调投递到主事件循环。
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Awaitable, Callable

from matrix.adapters.dedupe import EventDedupe
from matrix.models import AccountSpec, InboundEvent, Region

logger = logging.getLogger(__name__)

EventHandler = Callable[[InboundEvent], Awaitable[None]]


def parse_p2_event(payload: Any, account: AccountSpec) -> InboundEvent | None:
    """把 lark-oapi 的 P2ImMessageReceiveV1 转成内部 InboundEvent。"""
    try:
        header = payload.header
        event = payload.event
        message = event.message
    except AttributeError:
        return None

    if getattr(header, "event_type", "") not in ("im.message.receive_v1", None):
        return None

    sender_open_id = ""
    try:
        sender_open_id = event.sender.sender_id.open_id or ""
    except AttributeError:
        pass

    mentions = getattr(message, "mentions", None) or []
    is_mentioned = False
    for m in mentions:
        try:
            if m.id.open_id == account.user_open_id:
                is_mentioned = True
                break
        except AttributeError:
            continue

    text = ""
    content = getattr(message, "content", "") or ""
    try:
        import json

        parsed = json.loads(content) if isinstance(content, str) else content
        text = str(parsed.get("text", "")) if isinstance(parsed, dict) else str(parsed)
    except (ValueError, TypeError):
        text = str(content)

    return InboundEvent(
        event_id=str(getattr(header, "event_id", "") or ""),
        account_id=account.account_id,
        region=account.region,
        chat_id=str(getattr(message, "chat_id", "") or ""),
        message_id=str(getattr(message, "message_id", "") or ""),
        sender_open_id=sender_open_id,
        text=text,
        thread_id=str(getattr(message, "thread_id", None) or "root"),
        chat_type=str(getattr(message, "chat_type", "group") or "group"),
        is_mentioned=is_mentioned,
        priority=1 if is_mentioned else 10,
    )


class LarkWSSubscriber:
    """在独立线程里跑官方 WS 客户端，把事件安全地投递回 asyncio 主循环。"""

    def __init__(
        self,
        account: AccountSpec,
        on_event: EventHandler,
        dedupe: EventDedupe,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.account = account
        self._on_event = on_event
        self._dedupe = dedupe
        self._loop = loop
        self._client: Any = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self.delivered = 0
        self.duplicates = 0

    # ── 生命周期 ────────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run,
            name=f"lark-ws-{self.account.account_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        client = self._client
        if client is not None:
            try:
                client._disconnect_sync() if hasattr(client, "_disconnect_sync") else None
            except Exception:  # pragma: no cover - 尽力而为
                pass
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    # ── 内部 ────────────────────────────────────────────────────────────────
    def _run(self) -> None:
        try:
            import lark_oapi as lark
            from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
        except ImportError:
            logger.error(
                "lark-oapi 未安装：%s 的长连接无法建立（pip install lark-oapi）",
                self.account.account_id,
            )
            return

        # SDK 的 start() 是阻塞的，且会在无事件循环时自建一个，故放进独立线程
        asyncio.set_event_loop(asyncio.new_event_loop())

        handler = (
            EventDispatcherHandler.builder("", "")
            .register_p2_im_message_receive_v1(self._handle_p2_message)
            .build()
        )
        domain = (
            lark.FEISHU_DOMAIN
            if self.account.region is Region.FEISHU
            else lark.LARK_DOMAIN
        )
        client = lark.ws.Client(
            self.account.app_id,
            self.account.app_secret,
            event_handler=handler,
            log_level=lark.LogLevel.INFO,
            domain=domain,
            auto_reconnect=True,
        )
        self._client = client
        logger.info("WS 连接中 account=%s region=%s", self.account.account_id, self.account.region.value)
        try:
            client.start()
        except Exception as exc:  # noqa: BLE001 - SDK 会抛多种异常
            logger.warning("WS 线程退出 account=%s: %s", self.account.account_id, exc)

    def _handle_p2_message(self, data: Any) -> None:
        event = parse_p2_event(data, self.account)
        if event is None:
            return
        if not self._dedupe.first_time(event.event_id):
            self.duplicates += 1
            logger.debug("重复事件已丢弃 event_id=%s", event.event_id)
            return

        self.delivered += 1
        self._dispatch(event)

    def _dispatch(self, event: InboundEvent) -> None:
        """把协程投递到主循环（SDK 回调线程里不能直接 await）。"""
        loop = self._loop
        if loop is None:
            logger.warning("未绑定主事件循环，丢弃事件 %s", event.event_id)
            return
        asyncio.run_coroutine_threadsafe(self._safe_handle(event), loop)

    async def _safe_handle(self, event: InboundEvent) -> None:
        try:
            await self._on_event(event)
        except Exception:  # pragma: no cover - 防御性
            logger.exception("处理事件失败 event_id=%s", event.event_id)
