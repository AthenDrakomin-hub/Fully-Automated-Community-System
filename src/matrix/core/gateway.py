"""唯一出站口：去重 → 配额 → 拟人延迟 → 发送 → 计数与落库。

之前有三条出站路径（hook 扣配额、adapter 再扣一次、Agent 工具直发），
导致 per_minute_max=3 实际只能发 1~2 条，且同一句话可能发两遍。
所有出站必须经过这里。
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections import OrderedDict

from matrix.adapters.dedupe import EventDedupe
from matrix.api.storage import CounterStore
from matrix.models import OutboundMessage, PersonaSpec
from matrix.policy.humanize import HumanizeStrategy
from matrix.policy.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)


class RateLimitBlockedError(RuntimeError):
    """被限流或熔断拦截。"""


class DuplicateMessageError(RuntimeError):
    """同一内容在窗口内重复发送。"""


class MessageGateway:
    def __init__(
        self,
        transport,  # 提供 send_raw(message) -> dict
        rate_limiter: RateLimiter,
        humanize: HumanizeStrategy | None = None,
        counters: CounterStore | None = None,
        logbus=None,
        dedupe_window_sec: float = 600.0,
        dedupe_capacity: int = 2000,
    ) -> None:
        self._transport = transport
        self._limiter = rate_limiter
        self._humanize = humanize
        self._counters = counters
        self._logbus = logbus
        self._dedupe = EventDedupe(capacity=dedupe_capacity)
        self._window: float = dedupe_window_sec
        self._sent_at: OrderedDict[str, float] = OrderedDict()

    # ── 对外 ────────────────────────────────────────────────────────────────
    async def send(
        self,
        message: OutboundMessage,
        persona: PersonaSpec | None = None,
        idem_key: str | None = None,
    ) -> dict:
        key = idem_key or self._fingerprint(message)
        if self._is_recent_duplicate(key):
            self._emit(
                f"拦截重复发送 {message.account_id}→{message.chat_id}",
                level="WARN",
                message=message,
            )
            raise DuplicateMessageError("相同内容在去重窗口内已发送")

        policy = persona.rate_limit if persona is not None else None
        if policy is not None:
            decision = self._limiter.check_and_consume(
                message.account_id, message.chat_id, policy
            )
            if not decision.allowed:
                if self._counters is not None:
                    self._counters.bump(blocked=1)
                self._emit(
                    f"出站被拦截（{decision.reason}），{decision.retry_after_sec:.0f}s 后可重试",
                    level="WARN",
                    message=message,
                )
                raise RateLimitBlockedError(
                    f"{decision.reason}，retry_after={decision.retry_after_sec:.0f}s"
                )

        if self._humanize is not None:
            await self._humanize.before_send(message, persona=persona)

        try:
            result = await self._transport.send_raw(message)
        except Exception as exc:
            if policy is not None:
                tripped = self._limiter.record_failure(message.account_id, policy)
                if tripped:
                    self._emit(
                        f"连续失败触发熔断（{exc.__class__.__name__}），冷却 "
                        f"{policy.circuit_breaker_cooldown_sec:.0f}s",
                        level="ERROR",
                        message=message,
                    )
            raise
        else:
            self._limiter.record_success(message.account_id)
            self._mark_sent(key)
            if self._counters is not None:
                self._counters.bump(sent=1)
                self._counters.log_message(
                    message.account_id, message.chat_id, message.text
                )
            self._emit(
                f"已发送到 {message.chat_id}：{_preview(message.text)}",
                level="INFO",
                message=message,
            )
            return result

    # ── 内部 ────────────────────────────────────────────────────────────────
    @staticmethod
    def _fingerprint(message: OutboundMessage) -> str:
        raw = f"{message.account_id}|{message.chat_id}|{message.msg_type}|{message.text}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _is_recent_duplicate(self, key: str) -> bool:
        now = time.monotonic()
        # 清理过期键
        while self._sent_at:
            k, ts = next(iter(self._sent_at.items()))
            if now - ts > self._window:
                self._sent_at.popitem(last=False)
            else:
                break
        return key in self._sent_at

    def _mark_sent(self, key: str) -> None:
        self._sent_at[key] = time.monotonic()
        while len(self._sent_at) > 2000:
            self._sent_at.popitem(last=False)

    def _emit(self, text: str, level: str, message: OutboundMessage) -> None:
        logger.log(
            {"INFO": logging.INFO, "WARN": logging.WARNING, "ERROR": logging.ERROR}.get(
                level, logging.INFO
            ),
            text,
        )
        if self._logbus is not None:
            self._logbus.emit(
                text, level=level, account_id=message.account_id, chat_id=message.chat_id
            )


def _preview(text: str, limit: int = 40) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"
