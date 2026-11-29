"""Lightweight asyncio.PriorityQueue + asyncio.Semaphore matrix event dispatcher."""

from __future__ import annotations

import asyncio
import itertools
import logging
import sys
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from matrix.models import InboundEvent
from matrix.scheduler.session_lock import SessionLockManager

logger = logging.getLogger(__name__)

EventHandler = Callable[[InboundEvent], Awaitable[None]]


@dataclass(order=True, slots=True)
class _QueuedItem:
    priority: int
    seq: int
    event: InboundEvent | None = field(default=None, compare=False)


class MatrixDispatcher:
    """Dispatches inbound events concurrently across chats while serializing within a session."""

    def __init__(
        self,
        handler: EventHandler,
        max_concurrency: int = 20,
        worker_count: int = 8,
        lock_manager: SessionLockManager | None = None,
    ) -> None:
        if max_concurrency < 1 or worker_count < 1:
            raise ValueError("max_concurrency and worker_count must be >= 1.")
        self._handler = handler
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._worker_count = worker_count
        self._locks = lock_manager or SessionLockManager()
        self._queue: asyncio.PriorityQueue[_QueuedItem] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._workers: list[asyncio.Task[None]] = []
        self._running = False

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._workers = [
            asyncio.create_task(self._worker_loop(i), name=f"matrix-worker-{i}")
            for i in range(self._worker_count)
        ]

    async def enqueue(self, event: InboundEvent) -> None:
        item = _QueuedItem(
            priority=event.priority,
            seq=next(self._seq),
            event=event,
        )
        await self._queue.put(item)

    async def stop(self, drain: bool = True) -> None:
        if not self._running:
            return
        if drain:
            await self._queue.join()
        self._running = False
        for _ in self._workers:
            await self._queue.put(
                _QueuedItem(priority=sys.maxsize, seq=next(self._seq), event=None)
            )
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def _worker_loop(self, worker_idx: int) -> None:
        while True:
            item = await self._queue.get()
            if item.event is None:
                self._queue.task_done()
                break
            event = item.event
            lock = self._locks.get_lock(
                event.account_id, event.chat_id, event.thread_id
            )
            try:
                async with lock:
                    async with self._semaphore:
                        await self._handler(event)
            except Exception:
                logger.exception(
                    "Worker %s failed processing event %s for account=%s chat=%s",
                    worker_idx,
                    event.event_id,
                    event.account_id,
                    event.chat_id,
                )
            finally:
                self._queue.task_done()
