"""Tests for core/orchestrator.py async LRU cache, idle eviction, and persona consistency."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from matrix.adapters.base import BaseAdapter, EventCallback
from matrix.agents.worker import DryRunMockAgentFactory
from matrix.core.orchestrator import MatrixOrchestrator
from matrix.infra.config_manager import ConfigManager
from matrix.models import AccountSpec, InboundEvent, OutboundMessage, Region
from matrix.policy.humanize import SimpleRandomDelayStrategy
from matrix.policy.persona_engine import PersonaEngine


class _RecordingAdapter(BaseAdapter):
    def __init__(self) -> None:
        self.sent: list[OutboundMessage] = []

    def register_account(self, account: AccountSpec) -> None:
        pass

    def on_event(self, callback: EventCallback) -> None:
        pass

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def send_message(self, message: OutboundMessage) -> dict[str, Any]:
        self.sent.append(message)
        return {"ok": True}

    async def react_emoji(
        self, account_id: str, message_id: str, emoji_type: str
    ) -> dict[str, Any]:
        return {"ok": True}


class _AlwaysActivePersonaEngine(PersonaEngine):
    def is_within_active_hours(
        self, account: AccountSpec, persona: Any, now_utc: datetime | None = None
    ) -> bool:
        return True


class OrchestratorLRUTests(unittest.IsolatedAsyncioTestCase):
    async def test_lru_eviction_idle_ttl_and_shared_persona_separate_conversations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            personas_dir = root / "config" / "personas" / "ops_persona"
            personas_dir.mkdir(parents=True, exist_ok=True)
            (personas_dir / "AGENTS.md").write_text("You are a calm engineer.", encoding="utf-8")
            (personas_dir / "persona.yaml").write_text(
                "persona_id: ops_persona\ndisplay_name: Ops\n", encoding="utf-8"
            )

            cfg = ConfigManager(workspace_root=root, config_dir=root / "config")
            persona_engine = _AlwaysActivePersonaEngine(root / "config" / "personas")
            adapter = _RecordingAdapter()
            factory = DryRunMockAgentFactory()

            clock = {"now": 1000.0}
            account = AccountSpec(
                account_id="acc_1",
                region=Region.FEISHU,
                app_id="app1",
                app_secret="sec1",
                user_open_id="ou_self",
                persona_id="ops_persona",
            )
            orch = MatrixOrchestrator(
                accounts={"acc_1": account},
                config_manager=cfg,
                persona_engine=persona_engine,
                adapter=adapter,
                agent_factory=factory,
                humanize=SimpleRandomDelayStrategy(0.0, 0.0),
                lru_capacity=2,
                idle_ttl_sec=900.0,
                time_fn=lambda: clock["now"],
            )

            def make_ev(chat_id: str, text: str) -> InboundEvent:
                return InboundEvent(
                    event_id=f"ev-{chat_id}-{clock['now']}",
                    account_id="acc_1",
                    region=Region.FEISHU,
                    chat_id=chat_id,
                    message_id=f"m-{chat_id}",
                    sender_open_id="ou_other",
                    text=text,
                    is_mentioned=True,
                )

            await orch.handle_event(make_ev("chat_A", "hello A"))
            clock["now"] += 10.0
            await orch.handle_event(make_ev("chat_B", "hello B"))

            conv_a_1 = cfg.load_conversation_id("acc_1", "chat_A")
            conv_b_1 = cfg.load_conversation_id("acc_1", "chat_B")
            self.assertIsNotNone(conv_a_1)
            self.assertIsNotNone(conv_b_1)
            self.assertNotEqual(conv_a_1, conv_b_1)
            self.assertEqual(orch.active_session_count, 2)

            # Both sessions share exact same persona
            self.assertEqual(factory.sessions[0].persona.persona_id, "ops_persona")
            self.assertEqual(factory.sessions[1].persona.persona_id, "ops_persona")

            # Adding chat_C triggers LRU capacity=2 eviction of chat_A
            clock["now"] += 10.0
            await orch.handle_event(make_ev("chat_C", "hello C"))
            self.assertEqual(orch.active_session_count, 2)
            self.assertFalse(orch.has_cached_session("acc_1", "chat_A"))
            self.assertTrue(factory.sessions[0].closed)

            # Waking chat_A again restores persisted conv_a_1
            clock["now"] += 10.0
            await orch.handle_event(make_ev("chat_A", "back in A"))
            self.assertEqual(factory.sessions[-1].conversation_id, conv_a_1)

            # Advancing clock past 15 minutes (900s) evicts all idle sessions
            clock["now"] += 950.0
            evicted = await orch.evict_idle_sessions()
            self.assertEqual(evicted, 2)
            self.assertEqual(orch.active_session_count, 0)
            await orch.stop()


if __name__ == "__main__":
    unittest.main()
