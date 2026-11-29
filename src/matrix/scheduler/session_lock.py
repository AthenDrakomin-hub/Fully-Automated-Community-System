"""Per-session asyncio.Lock isolation preventing intra-chat context pollution."""

from __future__ import annotations

import asyncio


class SessionLockManager:
    """Maintains an asyncio.Lock keyed by (account_id, chat_id, thread_id)."""

    def __init__(self) -> None:
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}

    def get_lock(
        self,
        account_id: str,
        chat_id: str,
        thread_id: str = "root",
    ) -> asyncio.Lock:
        key = (account_id, chat_id, thread_id or "root")
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def drop_lock(
        self,
        account_id: str,
        chat_id: str,
        thread_id: str = "root",
    ) -> None:
        key = (account_id, chat_id, thread_id or "root")
        lock = self._locks.get(key)
        if lock is not None and not lock.locked():
            self._locks.pop(key, None)

    @property
    def lock_count(self) -> int:
        return len(self._locks)
