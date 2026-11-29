"""Async LRU Agent session orchestrator with idle eviction and save_dir persistence."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Protocol

from matrix.adapters.base import BaseAdapter
from matrix.infra.config_manager import ConfigManager
from matrix.models import AccountSpec, InboundEvent, OutboundMessage, PersonaSpec
from matrix.policy.humanize import HumanizeStrategy, SimpleRandomDelayStrategy
from matrix.policy.persona_engine import PersonaEngine

logger = logging.getLogger(__name__)


class AgentSessionHandle(Protocol):
    """Runtime handle for an active (account_id, chat_id) Agent instance."""

    @property
    def conversation_id(self) -> str: ...

    async def chat(self, prompt: str) -> str: ...

    async def close(self) -> None: ...


class AgentFactory(Protocol):
    """Creates or resumes an AgentSessionHandle backed by save_dir."""

    async def open_session(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        chat_id: str,
        save_dir: str,
        app_data_dir: str,
        conversation_id: str | None,
    ) -> AgentSessionHandle: ...


@dataclass(slots=True)
class _CachedSession:
    key: tuple[str, str]
    handle: AgentSessionHandle
    persona_id: str
    last_active_monotonic: float


class MatrixOrchestrator:
    """Manages on-demand (account_id, chat_id) Agent instances via an async LRU cache."""

    def __init__(
        self,
        accounts: dict[str, AccountSpec],
        config_manager: ConfigManager,
        persona_engine: PersonaEngine,
        adapter: BaseAdapter,
        agent_factory: AgentFactory,
        humanize: HumanizeStrategy | None = None,
        lru_capacity: int = 128,
        idle_ttl_sec: float = 900.0,
        reap_interval_sec: float = 60.0,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if lru_capacity < 1:
            raise ValueError("lru_capacity must be >= 1.")
        self._accounts = accounts
        self._config = config_manager
        self._personas = persona_engine
        self._adapter = adapter
        self._factory = agent_factory
        self._humanize = humanize or SimpleRandomDelayStrategy(1.0, 3.0)
        self._lru_capacity = lru_capacity
        self._idle_ttl_sec = idle_ttl_sec
        self._reap_interval_sec = reap_interval_sec
        self._now = time_fn

        self._cache: OrderedDict[tuple[str, str], _CachedSession] = OrderedDict()
        self._cache_lock = asyncio.Lock()
        self._reaper_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        """Start background idle-session reaper."""
        if self._reaper_task is not None and not self._reaper_task.done():
            return
        self._stop_event.clear()
        self._reaper_task = asyncio.create_task(
            self._reap_loop(), name="orchestrator-lru-reaper"
        )

    async def stop(self) -> None:
        """Stop reaper and close all cached Agent instances."""
        self._stop_event.set()
        if self._reaper_task is not None:
            self._reaper_task.cancel()
            await asyncio.gather(self._reaper_task, return_exceptions=True)
            self._reaper_task = None

        async with self._cache_lock:
            sessions = list(self._cache.values())
            self._cache.clear()
        for entry in sessions:
            await entry.handle.close()

    @property
    def active_session_count(self) -> int:
        return len(self._cache)

    def has_cached_session(self, account_id: str, chat_id: str) -> bool:
        return (account_id, chat_id) in self._cache

    async def handle_event(self, event: InboundEvent) -> str | None:
        """Process an inbound event under (account_id, chat_id) session context."""
        account = self._accounts.get(event.account_id)
        if account is None or not account.enabled:
            logger.debug("Ignoring event for unknown/disabled account %s", event.account_id)
            return None

        # Ignore self-echo messages
        if event.sender_open_id == account.user_open_id:
            return None

        # Same account_id shares the exact same Persona across all group chats
        persona = self._personas.get_persona(account.persona_id)

        if not self._personas.is_within_active_hours(account, persona):
            logger.info(
                "Account %s outside active hours (%s); skipping event %s",
                account.account_id,
                account.timezone,
                event.event_id,
            )
            return None

        if not self._humanize.should_reply(event, persona):
            logger.debug(
                "Account %s probabilistically skipped non-mentioned event %s",
                account.account_id,
                event.event_id,
            )
            return None

        session = await self.get_or_create_session(account, persona, event.chat_id)
        prompt = self._format_prompt(event)
        reply_text = (await session.chat(prompt)).strip()
        if not reply_text:
            return None

        outbound = OutboundMessage(
            account_id=account.account_id,
            chat_id=event.chat_id,
            text=reply_text,
            reply_to_message_id=event.message_id or None,
            thread_id=event.thread_id,
        )
        await self._adapter.send_message(outbound)
        return reply_text

    async def get_or_create_session(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        chat_id: str,
    ) -> AgentSessionHandle:
        """Fetch MRU Agent session or lazily restore from save_dir + conversation_id."""
        key = (account.account_id, chat_id)
        evicted: list[_CachedSession] = []

        async with self._cache_lock:
            existing = self._cache.get(key)
            if existing is not None:
                existing.last_active_monotonic = self._now()
                self._cache.move_to_end(key)
                return existing.handle

            while len(self._cache) >= self._lru_capacity:
                _, oldest = self._cache.popitem(last=False)
                evicted.append(oldest)

        for entry in evicted:
            await entry.handle.close()

        paths = self._config.get_profile_paths(account.account_id)
        persisted_conv_id = self._config.load_conversation_id(account.account_id, chat_id)
        handle = await self._factory.open_session(
            account=account,
            persona=persona,
            chat_id=chat_id,
            save_dir=str(paths.agent_save_dir),
            app_data_dir=str(paths.agent_data_dir),
            conversation_id=persisted_conv_id,
        )
        if handle.conversation_id:
            self._config.save_conversation_id(
                account.account_id, chat_id, handle.conversation_id
            )

        async with self._cache_lock:
            # Guard against concurrent creation for the same key
            if key in self._cache:
                await handle.close()
                cached = self._cache[key]
                cached.last_active_monotonic = self._now()
                self._cache.move_to_end(key)
                return cached.handle

            self._cache[key] = _CachedSession(
                key=key,
                handle=handle,
                persona_id=persona.persona_id,
                last_active_monotonic=self._now(),
            )
            return handle

    async def evict_idle_sessions(self) -> int:
        """Destroy cached Agent instances idle longer than idle_ttl_sec (save_dir stays intact)."""
        now = self._now()
        to_close: list[_CachedSession] = []
        async with self._cache_lock:
            expired_keys = [
                key
                for key, entry in self._cache.items()
                if (now - entry.last_active_monotonic) >= self._idle_ttl_sec
            ]
            for key in expired_keys:
                to_close.append(self._cache.pop(key))

        for entry in to_close:
            await entry.handle.close()
            logger.info(
                "Evicted idle Agent session account=%s chat=%s (saved on disk)",
                entry.key[0],
                entry.key[1],
            )
        return len(to_close)

    async def _reap_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self._reap_interval_sec
                )
            except asyncio.TimeoutError:
                await self.evict_idle_sessions()

    @staticmethod
    def _format_prompt(event: InboundEvent) -> str:
        return (
            f"[region={event.region.value} chat_id={event.chat_id} "
            f"thread_id={event.thread_id} sender={event.sender_open_id} "
            f"mentioned={event.is_mentioned}]\n{event.text}"
        )
