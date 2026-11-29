"""Abstract BaseAdapter interface enabling pluggable channel transports."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable

from matrix.models import AccountSpec, InboundEvent, OutboundMessage

EventCallback = Callable[[InboundEvent], Awaitable[None]]


class BaseAdapter(ABC):
    """Channel adapter contract (Phase 1: pure Python WS+REST; Phase 2+: Playwright, etc.)."""

    @abstractmethod
    def register_account(self, account: AccountSpec) -> None:
        """Register an isolated account with this adapter."""

    @abstractmethod
    def on_event(self, callback: EventCallback) -> None:
        """Register async callback invoked on normalized inbound events."""

    @abstractmethod
    async def start(self) -> None:
        """Start inbound event listeners and underlying HTTP resources."""

    @abstractmethod
    async def stop(self) -> None:
        """Gracefully close WebSocket connections and HTTP sessions."""

    @abstractmethod
    async def send_message(self, message: OutboundMessage) -> dict[str, Any]:
        """Send a text or card message on behalf of message.account_id."""

    @abstractmethod
    async def react_emoji(
        self,
        account_id: str,
        message_id: str,
        emoji_type: str,
    ) -> dict[str, Any]:
        """Add an emoji reaction to a message."""
