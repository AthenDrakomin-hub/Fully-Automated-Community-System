"""话术投放执行器：到点按序发送，失败不阻塞后续，可随时停。

不做任何内容加工：发出去的就是话术单里的原文（可选剥掉行首编号）。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from matrix.cast.store import CastStore
from matrix.models import OutboundMessage, PersonaSpec

logger = logging.getLogger(__name__)


@dataclass
class RunSummary:
    cast_id: str
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    stopped: bool = False
    failures: list[tuple[int, str]] = field(default_factory=list)


class CastRunner:
    def __init__(
        self,
        store: CastStore,
        gateway,
        clock=None,
        sleeper=None,
        retry_once_after: float = 8.0,
    ) -> None:
        self._store = store
        self._gateway = gateway
        self._clock = clock or (lambda: __import__("time").time())
        self._sleep = sleeper or asyncio.sleep
        self._retry_delay = retry_once_after

    async def run(
        self,
        cast_id: str,
        persona: PersonaSpec | None = None,
        stop_event: asyncio.Event | None = None,
        max_wait_sec: float | None = None,
    ) -> RunSummary:
        record = self._store.get_cast(cast_id)
        if record is None:
            raise KeyError(f"找不到投放单 {cast_id}")

        summary = RunSummary(cast_id=cast_id)
        pending = self._store.messages(cast_id, status="pending")
        if not pending:
            return summary

        started = self._clock()
        for msg in pending:
            if stop_event is not None and stop_event.is_set():
                summary.stopped = True
                summary.skipped += self._store.skip_remaining(cast_id, "手动中止")
                break

            wait = msg.due_at - self._clock()
            if max_wait_sec is not None and wait > max_wait_sec:
                logger.warning(
                    "第 %d 条需等待 %.0fs 超过上限，停止后续（保留 pending）", msg.seq, wait
                )
                summary.stopped = True
                break
            if wait > 0:
                await self._wait(wait, stop_event)
                if stop_event is not None and stop_event.is_set():
                    summary.stopped = True
                    summary.skipped += self._store.skip_remaining(cast_id, "手动中止")
                    break

            ok, err, ext_id = await self._send_one(record, msg, persona)
            if ok:
                self._store.mark(msg.id, "sent", message_id=ext_id)
                summary.sent += 1
            else:
                # 只重试一次，仍失败就记下并继续，绝不卡住整条时间轴
                logger.warning("第 %d 条发送失败：%s，%.0fs 后重试一次", msg.seq, err, self._retry_delay)
                await self._sleep(self._retry_delay)
                ok, err, ext_id = await self._send_one(record, msg, persona)
                if ok:
                    self._store.mark(msg.id, "sent", message_id=ext_id)
                    summary.sent += 1
                else:
                    self._store.mark(msg.id, "failed", error=str(err))
                    summary.failed += 1
                    summary.failures.append((msg.seq, str(err)))

        logger.info(
            "投放结束 %s：发送 %d / 失败 %d / 跳过 %d，用时 %.0fs",
            cast_id, summary.sent, summary.failed, summary.skipped, self._clock() - started,
        )
        return summary

    # ── 内部 ────────────────────────────────────────────────────────────────
    async def _send_one(self, record, msg, persona) -> tuple[bool, str | None, str | None]:
        outbound = OutboundMessage(
            account_id=record.account_id,
            chat_id=record.chat_id,
            text=msg.text,
        )
        try:
            result = await self._gateway.send(
                outbound,
                persona=persona,
                idem_key=f"cast:{record.cast_id}:{msg.seq}",
            )
        except Exception as exc:  # noqa: BLE001 - 各类发送异常统一记录
            return False, f"{exc.__class__.__name__}: {exc}", None

        ext_id = None
        if isinstance(result, dict):
            data = result.get("data") or {}
            if isinstance(data, dict):
                ext_id = data.get("message_id")
        return True, None, ext_id

    async def _wait(self, seconds: float, stop_event: asyncio.Event | None) -> None:
        """分片睡眠，保证中止指令能在一秒内生效。"""
        remaining = seconds
        while remaining > 0:
            if stop_event is not None and stop_event.is_set():
                return
            step = min(1.0, remaining)
            await self._sleep(step)
            remaining -= step
