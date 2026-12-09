"""适配器测试：出站通道 / 网关委托 / SDK 事件解析。"""

from __future__ import annotations

import unittest
from typing import Any

from matrix.adapters.dedupe import EventDedupe
from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.adapters.lark_ws_sdk import parse_p2_event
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


class _GatewayStub:
    def __init__(self) -> None:
        self.seen: list[OutboundMessage] = []

    async def send(self, message: OutboundMessage, persona=None, idem_key=None):
        self.seen.append(message)
        return {"code": 0, "via": "gateway"}


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def test_sdk_payload_normalization(self) -> None:
        """SDK 事件对象 → InboundEvent（含 @ 判定与线程 id）。"""
        from types import SimpleNamespace as NS

        acc = AccountSpec(
            account_id="global_1",
            region=Region.LARK,
            app_id="cli_x",
            app_secret="sec_x",
            user_open_id="ou_bot_self",
        )
        payload = NS(
            header=NS(event_type="im.message.receive_v1", event_id="ev_1"),
            event=NS(
                sender=NS(sender_id=NS(open_id="ou_sender")),
                message=NS(
                    chat_id="oc_1",
                    message_id="om_1",
                    chat_type="group",
                    thread_id="omt_9",
                    content='{"text":"@bot hello"}',
                    mentions=[NS(id=NS(open_id="ou_bot_self"))],
                ),
            ),
        )
        ev = parse_p2_event(payload, acc)
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.region, Region.LARK)
        self.assertTrue(ev.is_mentioned)
        self.assertEqual(ev.priority, 1)
        self.assertEqual(ev.thread_id, "omt_9")
        self.assertEqual(ev.text, "@bot hello")

    async def test_adapter_delegates_to_gateway_when_attached(self) -> None:
        fake_rest = _FakeRestClient()
        adapter = FeishuLarkAdapter(
            rest_client=fake_rest,
            humanize=SimpleRandomDelayStrategy(0.0, 0.0),
        )
        acc = AccountSpec("cn_1", Region.FEISHU, "app", "sec", "ou_self")
        adapter.register_account(acc)

        gateway = _GatewayStub()
        adapter.attach_gateway(gateway)

        res = await adapter.send_message(
            OutboundMessage(account_id="cn_1", chat_id="oc_1", text="收到")
        )
        self.assertEqual(res["via"], "gateway")
        self.assertEqual(len(gateway.seen), 1)
        # 走网关时适配器自己不再直发
        self.assertEqual(fake_rest.calls, [])

    async def test_adapter_falls_back_to_raw_send_without_gateway(self) -> None:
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

    async def test_inbound_dedupe_blocks_repeat_delivery(self) -> None:
        from types import SimpleNamespace as NS

        adapter = FeishuLarkAdapter(rest_client=_FakeRestClient())
        acc = AccountSpec("cn_1", Region.FEISHU, "app", "sec", "ou_self")
        adapter.register_account(acc)
        adapter._dedupe = EventDedupe(capacity=10)  # noqa: SLF001

        seen: list[str] = []

        async def cb(ev) -> None:
            seen.append(ev.event_id)

        adapter.on_event(cb)

        payload = NS(
            header=NS(event_type="im.message.receive_v1", event_id="evt_dup"),
            event=NS(
                sender=NS(sender_id=NS(open_id="ou_sender")),
                message=NS(
                    chat_id="oc_1",
                    message_id="om_1",
                    chat_type="group",
                    thread_id=None,
                    content='{"text":"hi"}',
                    mentions=[],
                ),
            ),
        )
        ev = parse_p2_event(payload, acc)
        assert ev is not None
        await adapter._dispatch_inbound(ev)  # noqa: SLF001
        await adapter._dispatch_inbound(ev)  # noqa: SLF001
        self.assertEqual(seen, ["evt_dup"])


if __name__ == "__main__":
    unittest.main()
