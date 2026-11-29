"""Humanization strategies for anti-risk outbound messaging."""

from __future__ import annotations

import asyncio
import random
from abc import ABC, abstractmethod

from matrix.models import InboundEvent, OutboundMessage, PersonaSpec


class HumanizeStrategy(ABC):
    """Abstract interface for human-like pacing and interaction decisions."""

    @abstractmethod
    async def before_send(
        self,
        message: OutboundMessage,
        persona: PersonaSpec | None = None,
    ) -> float:
        """Apply pre-send humanization delay and return actual sleep duration (seconds)."""

    @abstractmethod
    def should_reply(self, event: InboundEvent, persona: PersonaSpec) -> bool:
        """Decide whether an account should respond to an incoming group event."""


class SimpleRandomDelayStrategy(HumanizeStrategy):
    """Skeleton humanize strategy applying a bounded random delay (default 1-3s)."""

    def __init__(
        self,
        min_delay_sec: float = 1.0,
        max_delay_sec: float = 3.0,
        rng: random.Random | None = None,
    ) -> None:
        if min_delay_sec < 0 or max_delay_sec < min_delay_sec:
            raise ValueError("Invalid delay bounds.")
        self.min_delay_sec = min_delay_sec
        self.max_delay_sec = max_delay_sec
        self._rng = rng or random.Random()

    async def before_send(
        self,
        message: OutboundMessage,
        persona: PersonaSpec | None = None,
    ) -> float:
        low = persona.min_delay_sec if persona is not None else self.min_delay_sec
        high = persona.max_delay_sec if persona is not None else self.max_delay_sec
        delay = self._rng.uniform(low, max(low, high))
        if delay > 0:
            await asyncio.sleep(delay)
        return delay

    def should_reply(self, event: InboundEvent, persona: PersonaSpec) -> bool:
        if event.is_mentioned or event.chat_type == "p2p":
            return True
        return self._rng.random() <= persona.reply_probability
