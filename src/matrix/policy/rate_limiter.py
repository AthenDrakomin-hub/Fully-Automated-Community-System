"""Per-account & per-chat rate limiter with consecutive-failure circuit breaker."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from matrix.models import RateLimitPolicy


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Result of checking whether an outbound action is allowed."""

    allowed: bool
    reason: str = "ok"
    retry_after_sec: float = 0.0


class RateLimiter:
    """Sliding-window rate limiter + circuit breaker per account and chat."""

    def __init__(self, time_fn=time.monotonic) -> None:
        self._now = time_fn
        self._minute_hits: dict[str, deque[float]] = {}
        self._hour_hits: dict[str, deque[float]] = {}
        self._day_hits: dict[str, deque[float]] = {}
        self._last_chat_hit: dict[tuple[str, str], float] = {}
        self._consecutive_failures: dict[str, int] = {}
        self._circuit_open_until: dict[str, float] = {}

    def check_and_consume(
        self,
        account_id: str,
        chat_id: str,
        policy: RateLimitPolicy,
    ) -> RateLimitDecision:
        """Check circuit breaker, chat cooldown, and window quotas; consume slot if allowed."""
        now = self._now()

        open_until = self._circuit_open_until.get(account_id, 0.0)
        if now < open_until:
            return RateLimitDecision(
                allowed=False,
                reason="circuit_breaker_open",
                retry_after_sec=open_until - now,
            )

        last_chat = self._last_chat_hit.get((account_id, chat_id))
        if last_chat is not None and (now - last_chat) < policy.chat_cooldown_sec:
            return RateLimitDecision(
                allowed=False,
                reason="chat_cooldown",
                retry_after_sec=policy.chat_cooldown_sec - (now - last_chat),
            )

        min_q = self._prune(self._minute_hits.setdefault(account_id, deque()), now, 60.0)
        if len(min_q) >= policy.per_minute_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_minute_limit",
                retry_after_sec=60.0 - (now - min_q[0]),
            )

        hour_q = self._prune(self._hour_hits.setdefault(account_id, deque()), now, 3600.0)
        if len(hour_q) >= policy.per_hour_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_hour_limit",
                retry_after_sec=3600.0 - (now - hour_q[0]),
            )

        day_q = self._prune(self._day_hits.setdefault(account_id, deque()), now, 86400.0)
        if len(day_q) >= policy.per_day_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_day_limit",
                retry_after_sec=86400.0 - (now - day_q[0]),
            )

        min_q.append(now)
        hour_q.append(now)
        day_q.append(now)
        self._last_chat_hit[(account_id, chat_id)] = now
        return RateLimitDecision(allowed=True)

    def check_only(
        self,
        account_id: str,
        chat_id: str,
        policy: RateLimitPolicy,
    ) -> RateLimitDecision:
        """只判不扣。供 SDK hook 预检使用，真正扣减由 MessageGateway 统一完成。"""
        now = self._now()

        open_until = self._circuit_open_until.get(account_id, 0.0)
        if now < open_until:
            return RateLimitDecision(
                allowed=False,
                reason="circuit_breaker_open",
                retry_after_sec=open_until - now,
            )

        last_chat = self._last_chat_hit.get((account_id, chat_id))
        if last_chat is not None and (now - last_chat) < policy.chat_cooldown_sec:
            return RateLimitDecision(
                allowed=False,
                reason="chat_cooldown",
                retry_after_sec=policy.chat_cooldown_sec - (now - last_chat),
            )

        min_q = self._prune(self._minute_hits.setdefault(account_id, deque()), now, 60.0)
        if len(min_q) >= policy.per_minute_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_minute_limit",
                retry_after_sec=60.0 - (now - min_q[0]),
            )

        hour_q = self._prune(self._hour_hits.setdefault(account_id, deque()), now, 3600.0)
        if len(hour_q) >= policy.per_hour_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_hour_limit",
                retry_after_sec=3600.0 - (now - hour_q[0]),
            )

        day_q = self._prune(self._day_hits.setdefault(account_id, deque()), now, 86400.0)
        if len(day_q) >= policy.per_day_max:
            return RateLimitDecision(
                allowed=False,
                reason="per_day_limit",
                retry_after_sec=86400.0 - (now - day_q[0]),
            )

        return RateLimitDecision(allowed=True)

    def record_success(self, account_id: str) -> None:
        self._consecutive_failures[account_id] = 0
        self._circuit_open_until.pop(account_id, None)

    def record_failure(self, account_id: str, policy: RateLimitPolicy) -> bool:
        """Increment failure count; returns True if circuit breaker tripped open."""
        failures = self._consecutive_failures.get(account_id, 0) + 1
        self._consecutive_failures[account_id] = failures
        if failures >= policy.circuit_breaker_failures:
            self._circuit_open_until[account_id] = (
                self._now() + policy.circuit_breaker_cooldown_sec
            )
            return True
        return False

    @staticmethod
    def _prune(window: deque[float], now: float, horizon_sec: float) -> deque[float]:
        cutoff = now - horizon_sec
        while window and window[0] <= cutoff:
            window.popleft()
        return window
