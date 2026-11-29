"""Tests for asyncio scheduler locks/semaphore, rate limiter circuit breaker, and humanize delay."""

from __future__ import annotations

import asyncio
import random
import unittest

from matrix.models import InboundEvent, OutboundMessage, RateLimitPolicy, Region
from matrix.policy.humanize import SimpleRandomDelayStrategy
from matrix.policy.rate_limiter import RateLimiter
from matrix.scheduler.dispatcher import MatrixDispatcher


class SchedulerAndPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_session_lock_serializes_same_chat_while_semaphore_caps_concurrency(self) -> None:
        in_flight_per_chat: dict[str, int] = {}
        max_overlap_same_chat = 0
        global_in_flight = 0
        max_global_in_flight = 0

        async def handler(ev: InboundEvent) -> None:
            nonlocal max_overlap_same_chat, global_in_flight, max_global_in_flight
            key = f"{ev.account_id}:{ev.chat_id}"
            in_flight_per_chat[key] = in_flight_per_chat.get(key, 0) + 1
            max_overlap_same_chat = max(max_overlap_same_chat, in_flight_per_chat[key])
            global_in_flight += 1
            max_global_in_flight = max(max_global_in_flight, global_in_flight)
            await asyncio.sleep(0.03)
            global_in_flight -= 1
            in_flight_per_chat[key] -= 1

        dispatcher = MatrixDispatcher(handler=handler, max_concurrency=2, worker_count=6)
        await dispatcher.start()

        # 4 events in same chat + 4 events in separate chats
        for i in range(4):
            await dispatcher.enqueue(
                InboundEvent(f"same-{i}", "acc1", Region.FEISHU, "chat_same", f"m{i}", "u1", "hi")
            )
            await dispatcher.enqueue(
                InboundEvent(f"diff-{i}", "acc1", Region.FEISHU, f"chat_{i}", f"m{i}", "u1", "hi")
            )

        await dispatcher.stop(drain=True)
        self.assertEqual(max_overlap_same_chat, 1)
        self.assertLessEqual(max_global_in_flight, 2)

    async def test_humanize_simple_random_delay_bounds(self) -> None:
        strategy = SimpleRandomDelayStrategy(
            min_delay_sec=0.01, max_delay_sec=0.03, rng=random.Random(42)
        )
        msg = OutboundMessage(account_id="a1", chat_id="c1", text="hello")
        applied = await strategy.before_send(msg)
        self.assertGreaterEqual(applied, 0.01)
        self.assertLessEqual(applied, 0.03)

    def test_rate_limiter_cooldown_and_circuit_breaker(self) -> None:
        clock = {"now": 100.0}
        rl = RateLimiter(time_fn=lambda: clock["now"])
        policy = RateLimitPolicy(
            per_minute_max=2,
            per_hour_max=10,
            per_day_max=50,
            chat_cooldown_sec=5.0,
            circuit_breaker_failures=2,
            circuit_breaker_cooldown_sec=60.0,
        )

        self.assertTrue(rl.check_and_consume("a1", "c1", policy).allowed)
        # Same chat within 5s cooldown blocked
        d_cool = rl.check_and_consume("a1", "c1", policy)
        self.assertFalse(d_cool.allowed)
        self.assertEqual(d_cool.reason, "chat_cooldown")

        # Different chat allowed up to per_minute_max=2
        self.assertTrue(rl.check_and_consume("a1", "c2", policy).allowed)
        d_min = rl.check_and_consume("a1", "c3", policy)
        self.assertFalse(d_min.allowed)
        self.assertEqual(d_min.reason, "per_minute_limit")

        # Consecutive failures trip circuit breaker
        clock["now"] += 70.0
        self.assertFalse(rl.record_failure("a1", policy))
        self.assertTrue(rl.record_failure("a1", policy))
        d_cb = rl.check_and_consume("a1", "c1", policy)
        self.assertFalse(d_cb.allowed)
        self.assertEqual(d_cb.reason, "circuit_breaker_open")


if __name__ == "__main__":
    unittest.main()
