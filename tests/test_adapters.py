"""Tests for pure Python Feishu/Lark WS frame parsing and adapter outbound flow."""

from __future__ import annotations

import json
import unittest
from typing import Any

from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.adapters.lark_ws import FeishuLarkWSClient
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.models import AccountSpec, OutboundMessage, Region
from matrix.policy.humanize import SimpleRandomDelayStrategy


class _FakeRestClient(FeishuLarkRestClient):
    def __init__(self) -> None:
        self._proxies = StickyProxyPool()
        self.calls: list[tuple[AccountSpec, OutboundMessage]] = []

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def send_message(
        self, account: AccountSpec, message: OutboundMessage
    ) -> dict[str, Any]:
        self.calls.append((account, message))
        return {"code": 0, "data": {"message_id": "om_mock_1"}}


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def test_ws_parse_frame_detects_mention_and_region(self) -> None:
        acc = AccountSpec(
            account_id="global_1",
            region=Region.LARK,
            app_id="cli_x",
            app_secret="sec_x",
            user_open_id="ou_bot_self",
        )

        async def noop(_ev):
            return None

        ws = FeishuLarkWSClient(acc, StickyProxyPool(), noop)
        frame = json.dumps(
            {
                "header": {"event_id": "ev_1", "event_type": "im.message.receive_v1"},
                "event": {
                    "sender": {"sender_id": {"open_id": "ou_sender"}},
                    "message": {
                        "message_id": "om_1",
                        "chat_id": "oc_1",
                        "chat_type": "group",
                        "thread_id": "omt_9",
                        "content": json.dumps({"text": "@bot hello"}),
                        "mentions": [{"id": {"open_id": "ou_bot_self"}}],
                    },
                },
            }
        )
        ev = ws.parse_frame(frame)
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.region, Region.LARK)
        self.assertTrue(ev.is_mentioned)
        self.assertEqual(ev.priority, 1)
        self.assertEqual(ev.thread_id, "omt_9")
        self.assertEqual(ev.text, "@bot hello")

    async def test_adapter_send_message_invokes_humanize_and_rest(self) -> None:
        fake_rest = _FakeRestClient()
        adapter = FeishuLarkAdapter(
            rest_client=fake_rest,
            humanize=SimpleRandomDelayStrategy(0.0, 0.0),
        )
        acc = AccountSpec("cn_1", Region.FEISHU, "app", "sec", "ou_self")
        adapter.register_account(acc)

        res = await adapter.send_message(
            OutboundMessage(account_id="cn_1", chat_id="oc_1", text="收到")
        )
        self.assertEqual(res["code"], 0)
        self.assertEqual(len(fake_rest.calls), 1)
        self.assertEqual(fake_rest.calls[0][1].text, "收到")


if __name__ == "__main__":
    unittest.main()
