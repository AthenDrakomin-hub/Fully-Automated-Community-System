"""日志总线：loguru sink → 环形缓冲 → 多个 WebSocket 订阅者。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import deque
from datetime import datetime, timezone

from matrix.api.schemas import LogEntry

_BUILTIN_LEVEL = {
    "DEBUG": "DEBUG",
    "INFO": "INFO",
    "SUCCESS": "INFO",
    "WARNING": "WARN",
    "ERROR": "ERROR",
    "CRITICAL": "ERROR",
    "TRACE": "DEBUG",
}

logger = logging.getLogger(__name__)


class LogBus:
    """进程内日志扇出。写端可来自任意线程，读端是 asyncio 队列。"""

    def __init__(self, capacity: int = 1000) -> None:
        self._buffer: deque[LogEntry] = deque(maxlen=capacity)
        self._subscribers: set[asyncio.Queue[LogEntry]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    # ── 写 ──────────────────────────────────────────────────────────────────
    def push(self, entry: LogEntry) -> None:
        self._buffer.append(entry)
        if self._loop is None:
            return
        for q in list(self._subscribers):
            self._loop.call_soon_threadsafe(self._offer, q, entry)

    @staticmethod
    def _offer(q: asyncio.Queue[LogEntry], entry: LogEntry) -> None:
        try:
            q.put_nowait(entry)
        except asyncio.QueueFull:
            try:
                q.get_nowait()
                q.put_nowait(entry)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass

    def emit(
        self,
        message: str,
        level: str = "INFO",
        account_id: str | None = None,
        chat_id: str | None = None,
    ) -> None:
        """业务代码直接调用的入口（不必经过 logging）。"""
        self.push(
            LogEntry(
                id=uuid.uuid4().hex[:12],
                ts=datetime.now(timezone.utc).isoformat(),
                level=level,  # type: ignore[arg-type]
                account_id=account_id,
                chat_id=chat_id,
                message=message,
            )
        )

    # ── 读 ──────────────────────────────────────────────────────────────────
    def recent(self, limit: int = 200) -> list[LogEntry]:
        items = list(self._buffer)[-limit:]
        items.reverse()  # 新的在前
        return items

    def subscribe(self) -> asyncio.Queue[LogEntry]:
        q: asyncio.Queue[LogEntry] = asyncio.Queue(maxsize=500)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[LogEntry]) -> None:
        self._subscribers.discard(q)

    # ── loguru 桥 ───────────────────────────────────────────────────────────
    def loguru_sink(self, message) -> None:
        record = message.record
        extra = record["extra"] or {}
        self.push(
            LogEntry(
                id=uuid.uuid4().hex[:12],
                ts=record["time"].astimezone(timezone.utc).isoformat(),
                level=_BUILTIN_LEVEL.get(record["level"].name, "INFO"),  # type: ignore[arg-type]
                account_id=extra.get("account_id"),
                chat_id=extra.get("chat_id"),
                message=record["message"],
            )
        )

    def install_loguru(self) -> None:
        """把 loguru 的日志同时喂给总线（并保留控制台输出）。"""
        try:
            from loguru import logger as loguru_logger
        except ImportError:  # 未装时退化为标准 logging
            logger.info("loguru 未安装，日志总线仅接收业务 emit()")
            return
        loguru_logger.add(
            self.loguru_sink,
            level="INFO",
            format="{message}",
            enqueue=False,
            backtrace=False,
            diagnose=False,
        )
