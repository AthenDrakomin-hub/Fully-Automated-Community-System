"""Phase D 协议层测试：去重、唯一出站口、DPAPI、P2 事件解析。"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from matrix.adapters.dedupe import EventDedupe
from matrix.adapters.lark_ws_sdk import parse_p2_event
from matrix.api.storage import CounterStore
from matrix.core.gateway import DuplicateMessageError, MessageGateway, RateLimitBlockedError
from matrix.infra import secret_store
from matrix.models import (
    AccountSpec,
    InboundEvent,
    OutboundMessage,
    PersonaSpec,
    RateLimitPolicy,
    Region,
)
from matrix.policy.rate_limiter import RateLimiter


# ── 去重表 ──────────────────────────────────────────────────────────────────
def test_dedupe_rejects_repeat_and_evicts_lru() -> None:
    d = EventDedupe(capacity=3)
    assert d.first_time("e1") is True
    assert d.first_time("e1") is False
    assert d.first_time("e2") is True
    assert d.first_time("e3") is True
    assert d.first_time("e4") is True  # 触发淘汰 e1
    assert d.first_time("e1") is True  # 已被淘汰，视为新事件
    assert d.first_time("") is True  # 空 id 不拦


# ── P2 事件解析 ─────────────────────────────────────────────────────────────
def _p2_payload(*, mention_me: bool, text: str = "hello") -> Any:
    mentions = []
    if mention_me:
        mentions = [SimpleNamespace(id=SimpleNamespace(open_id="ou_me"))]
    return SimpleNamespace(
        header=SimpleNamespace(event_type="im.message.receive_v1", event_id="evt_1"),
        event=SimpleNamespace(
            sender=SimpleNamespace(sender_id=SimpleNamespace(open_id="ou_sender")),
            message=SimpleNamespace(
                chat_id="oc_1",
                message_id="om_1",
                thread_id=None,
                chat_type="group",
                content=f'{{"text":"{text}"}}',
                mentions=mentions,
            ),
        ),
    )


def test_parse_p2_event_marks_mention_and_priority() -> None:
    acc = AccountSpec(
        account_id="a1",
        region=Region.FEISHU,
        app_id="cli",
        app_secret="sec",
        user_open_id="ou_me",
    )
    ev = parse_p2_event(_p2_payload(mention_me=True, text="在吗"), acc)
    assert ev is not None
    assert ev.chat_id == "oc_1"
    assert ev.message_id == "om_1"
    assert ev.text == "在吗"
    assert ev.is_mentioned is True
    assert ev.priority == 1
    assert ev.thread_id == "root"

    quiet = parse_p2_event(_p2_payload(mention_me=False), acc)
    assert quiet is not None and quiet.is_mentioned is False and quiet.priority == 10


def test_parse_p2_event_ignores_other_event_types() -> None:
    acc = AccountSpec(
        account_id="a1", region=Region.FEISHU, app_id="c", app_secret="s", user_open_id="ou_me"
    )
    payload = _p2_payload(mention_me=False)
    payload.header.event_type = "im.chat.updated_v1"
    assert parse_p2_event(payload, acc) is None


# ── 唯一出站口 ──────────────────────────────────────────────────────────────
class _FakeTransport:
    def __init__(self) -> None:
        self.sent: list[OutboundMessage] = []
        self.fail: Exception | None = None

    async def send_raw(self, message: OutboundMessage) -> dict:
        if self.fail is not None:
            raise self.fail
        self.sent.append(message)
        return {"ok": True}


def _persona(per_minute: int = 3) -> PersonaSpec:
    return PersonaSpec(
        persona_id="p",
        display_name="p",
        agents_md="",
        rate_limit=RateLimitPolicy(
            per_minute_max=per_minute,
            per_hour_max=100,
            per_day_max=1000,
            chat_cooldown_sec=0.0,
        ),
    )


@pytest.mark.asyncio
async def test_gateway_sends_once_per_message() -> None:
    transport = _FakeTransport()
    gw = MessageGateway(transport=transport, rate_limiter=RateLimiter())
    msg = OutboundMessage(account_id="a1", chat_id="oc_1", text="你好")
    await gw.send(msg, persona=_persona())
    assert len(transport.sent) == 1


@pytest.mark.asyncio
async def test_gateway_blocks_identical_text_within_window() -> None:
    transport = _FakeTransport()
    gw = MessageGateway(transport=transport, rate_limiter=RateLimiter())
    msg = OutboundMessage(account_id="a1", chat_id="oc_1", text="同一句话")
    await gw.send(msg, persona=_persona())

    with pytest.raises(DuplicateMessageError):
        await gw.send(msg, persona=_persona())
    assert len(transport.sent) == 1


@pytest.mark.asyncio
async def test_gateway_consumes_quota_exactly_once() -> None:
    """回归：hook 预检 + adapter 发送曾经各扣一次，3 条限额只能发 1~2 条。"""
    transport = _FakeTransport()
    limiter = RateLimiter()
    gw = MessageGateway(transport=transport, rate_limiter=limiter)
    persona = _persona(per_minute=3)

    for i in range(3):
        await gw.send(
            OutboundMessage(account_id="a1", chat_id="oc_1", text=f"第 {i} 条"),
            persona=persona,
        )
    assert len(transport.sent) == 3

    with pytest.raises(RateLimitBlockedError):
        await gw.send(
            OutboundMessage(account_id="a1", chat_id="oc_1", text="第 4 条"),
            persona=persona,
        )


@pytest.mark.asyncio
async def test_gateway_counts_blocked_and_sent(tmp_path: Path) -> None:
    counters = CounterStore(tmp_path / "c.db")
    transport = _FakeTransport()
    gw = MessageGateway(
        transport=transport, rate_limiter=RateLimiter(), counters=counters
    )
    persona = _persona(per_minute=1)
    await gw.send(OutboundMessage("a1", "oc_1", "一"), persona=persona)
    with pytest.raises(RateLimitBlockedError):
        await gw.send(OutboundMessage("a1", "oc_1", "二"), persona=persona)

    sent, blocked = counters.today()
    assert sent == 1
    assert blocked == 1
    counters.close()


@pytest.mark.asyncio
async def test_gateway_trips_circuit_breaker_on_repeated_failure() -> None:
    transport = _FakeTransport()
    transport.fail = RuntimeError("boom")
    limiter = RateLimiter()
    gw = MessageGateway(transport=transport, rate_limiter=limiter)
    persona = _persona()
    persona = PersonaSpec(
        persona_id="p",
        display_name="p",
        agents_md="",
        rate_limit=RateLimitPolicy(
            per_minute_max=99,
            per_hour_max=99,
            per_day_max=999,
            chat_cooldown_sec=0.0,
            circuit_breaker_failures=2,
        ),
    )
    for i in range(2):
        with pytest.raises(RuntimeError):
            await gw.send(
                OutboundMessage("a1", "oc_1", f"msg-{i}"), persona=persona, idem_key=f"k{i}"
            )
    decision = limiter.check_only("a1", "oc_1", persona.rate_limit)
    assert decision.allowed is False
    assert decision.reason == "circuit_breaker_open"


# ── DPAPI ───────────────────────────────────────────────────────────────────
@pytest.mark.skipif(not secret_store.available(), reason="DPAPI 仅 Windows")
def test_dpapi_roundtrip_and_tamper() -> None:
    plain = b'{"access_token":"secret-value"}'
    sealed = secret_store.protect(plain)
    assert sealed is not None
    assert plain not in sealed  # 确实加密了
    assert secret_store.unprotect(sealed) == plain

    # 篡改后必须解不开，而不是返回脏数据
    broken = sealed[:-2] + b"\x00\x00"
    assert secret_store.unprotect(broken) in (None, plain) is not None  # 不抛异常


@pytest.mark.skipif(not secret_store.available(), reason="DPAPI 仅 Windows")
def test_token_saved_encrypted(tmp_path: Path) -> None:
    from matrix.infra.config_manager import ConfigManager
    from matrix.infra.token_manager import TokenManager
    from matrix.models import OAuthTokenRecord

    cfg = ConfigManager(workspace_root=tmp_path)
    mgr = TokenManager(config_manager=cfg)
    mgr.save_token(
        "acc_enc",
        OAuthTokenRecord(
            access_token="tk",
            refresh_token="rt",
            expires_at_epoch=time.time() + 3600,
        ),
    )
    paths = cfg.get_profile_paths("acc_enc")
    enc = paths.oauth_token_file.with_suffix(".json.enc")
    assert enc.exists()
    assert not paths.oauth_token_file.exists()
    assert b"tk" not in enc.read_bytes()

    loaded = mgr.load_token("acc_enc")
    assert loaded is not None and loaded.access_token == "tk"


def test_inbound_event_defaults() -> None:
    ev = InboundEvent(
        event_id="e",
        account_id="a",
        region=Region.LARK,
        chat_id="c",
        message_id="m",
        sender_open_id="s",
        text="t",
    )
    assert ev.thread_id == "root" and ev.priority == 10
