"""W2/W3/W4 测试：分层放行、发送前闸门、多群投放、数据回流。"""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

import pytest

from matrix.cast.parser import parse_script
from matrix.cast.store import CastStore
from matrix.models import AccountSpec, InboundEvent, Region
from matrix.policy.preflight import preflight, similarity
from matrix.policy.tiering import TIER_RULES, TierGate
from matrix.reflux import RefluxStore


def _acc(tier: str = "main", onboarded_at: str = "") -> AccountSpec:
    return AccountSpec(
        account_id="a1",
        region=Region.FEISHU,
        app_id="cli",
        app_secret="sec",
        user_open_id="ou",
        tier=tier,
        onboarded_at=onboarded_at,
    )


# ── W2 分层 ────────────────────────────────────────────────────────────────
def test_core_tier_daily_quota() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    decision = gate.evaluate(_acc("core"), already_sent=0, plan_count=10)
    assert decision.allowed is True
    assert decision.daily_max == TIER_RULES["core"].daily_max


def test_longtail_cannot_speak() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    decision = gate.evaluate(_acc("longtail"), already_sent=0)
    assert decision.allowed is False
    assert "不主动发言" in decision.reason


def test_main_tier_alternate_days() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    day = date(2026, 12, 10)
    decision = gate.evaluate(_acc("main"), already_sent=0)
    # 偶数日休息、奇数日可发；至少有一侧被拦
    if day.toordinal() % 2 == 0:
        assert decision.allowed is False
        forced = gate.evaluate(_acc("main"), already_sent=0, force=True)
        assert forced.allowed is True
    else:
        assert decision.allowed is True


def test_quota_exhausted_blocks() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    decision = gate.evaluate(_acc("core"), already_sent=40, plan_count=1)
    assert decision.allowed is False
    assert "名额已用完" in decision.reason


def test_warmup_tightens_limits() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    account = _acc("core", onboarded_at="2026-12-08")  # 第 2 天
    decision = gate.evaluate(account, already_sent=0, plan_count=3)
    assert decision.warmup is True
    assert decision.daily_max == 5
    assert decision.min_interval_sec >= 90
    assert decision.allow_links is False


def test_warmup_expires_after_7_days() -> None:
    gate = TierGate(today=date(2026, 12, 10))
    account = _acc("core", onboarded_at="2026-11-01")
    decision = gate.evaluate(account, already_sent=0, plan_count=3)
    assert decision.warmup is False
    assert decision.daily_max == TIER_RULES["core"].daily_max


# ── W3 闸门 ────────────────────────────────────────────────────────────────
def test_preflight_blocks_banned_words() -> None:
    lines = parse_script("1. 这个票保证收益，稳赚")
    report = preflight(lines)
    assert report.ok is False
    kinds = {f.kind for f in report.blockers}
    assert "banned" in kinds
    assert len(report.blockers) >= 2


def test_preflight_blocks_too_many_links() -> None:
    lines = parse_script("1. 看这里 https://a.com 还有 https://b.com")
    report = preflight(lines)
    assert any(f.kind == "links" and f.severity == "blocker" for f in report.findings)


def test_preflight_blocks_links_during_warmup() -> None:
    gate = TierGate(today=date(2026, 12, 10)).evaluate(
        _acc("core", onboarded_at="2026-12-09"), already_sent=0, plan_count=2
    )
    lines = parse_script("1. 资料在 www.example.com")
    report = preflight(lines, gate=gate)
    assert any(f.kind == "links" for f in report.blockers)


def test_preflight_flags_similar_lines() -> None:
    lines = parse_script(
        "1. 今天算力板块有资金进场，可以观察\n"
        "2. 今天算力板块有资金进场，可以观察。"
    )
    report = preflight(lines)
    assert any(f.kind == "similar" for f in report.findings)
    assert similarity(lines[0].text, lines[1].text) >= 0.85


def test_preflight_does_not_flag_real_rewrite() -> None:
    """改写过一半的不该报——否则每次都被无意义的提示淹没。"""
    lines = parse_script(
        "1. 今天算力板块有资金进场，可以观察\n"
        "2. 消费电子这边留意新品发布，先不动手"
    )
    report = preflight(lines)
    assert not [f for f in report.findings if f.kind == "similar"]
    assert similarity(lines[0].text, lines[1].text) < 0.85



def test_preflight_passes_clean_script() -> None:
    lines = parse_script("1. 大家早，今天先看量能\n2. 仓位轻的可以等回踩再动")
    report = preflight(lines)
    assert report.ok is True


# ── W1 多群 ────────────────────────────────────────────────────────────────
def test_multi_group_creates_one_cast_per_chat(tmp_path: Path) -> None:
    store = CastStore(tmp_path / "m.db")
    lines = parse_script("1. 一\n2. 二")
    groups = [("oc_a", "A群"), ("oc_b", "B群"), ("oc_c", "C群")]
    records = [
        store.create_cast(
            date="2026-12-10",
            account_id="a1",
            chat_id=cid,
            chat_name=name,
            start_at="09:15",
            interval_sec=30,
            lines=lines,
            start_epoch=1000.0 + i * 120,  # 群间错峰
        )
        for i, (cid, name) in enumerate(groups)
    ]
    assert len({r.cast_id for r in records}) == 3
    assert len(store.casts_on("2026-12-10")) == 3

    firsts = [store.messages(r.cast_id)[0].due_at for r in records]
    assert firsts == [1000.0, 1120.0, 1240.0]


def test_sent_today_counts_across_groups(tmp_path: Path) -> None:
    store = CastStore(tmp_path / "m.db")
    lines = parse_script("1. 一\n2. 二")
    for cid in ("oc_a", "oc_b"):
        rec = store.create_cast(
            date="2026-12-10",
            account_id="a1",
            chat_id=cid,
            chat_name=cid,
            start_at="09:15",
            interval_sec=30,
            lines=lines,
            start_epoch=0.0,
        )
        for m in store.messages(rec.cast_id):
            store.mark(m.id, "sent")
    assert store.sent_today("a1", "2026-12-10") == 4


# ── W4 回流 ────────────────────────────────────────────────────────────────
def _inbound(chat: str, ts: float, sender: str = "ou_1") -> InboundEvent:
    from datetime import datetime

    return InboundEvent(
        event_id=f"e{ts}",
        account_id="a1",
        region=Region.FEISHU,
        chat_id=chat,
        message_id=f"m{ts}",
        sender_open_id=sender,
        text="收到",
        received_at=datetime.fromtimestamp(ts),
    )


def test_reflux_counts_inbound_and_reply_window(tmp_path: Path) -> None:
    db = tmp_path / "r.db"
    reflux = RefluxStore(db)

    day = date(2026, 12, 10)
    base = time.mktime(day.timetuple())
    # 模拟 2 条发出（message_log 由 gateway 写，这里直接插）
    import sqlite3

    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO message_log(ts, account_id, chat_id, text, blocked) VALUES(?,?,?,?,0)",
        (base + 100, "a1", "oc_a", "第一条"),
    )
    conn.execute(
        "INSERT INTO message_log(ts, account_id, chat_id, text, blocked) VALUES(?,?,?,?,0)",
        (base + 1000, "a1", "oc_a", "第二条"),
    )
    conn.commit()
    conn.close()

    reflux.record_inbound(_inbound("oc_a", base + 200, "ou_x"))   # 首条后 100s
    reflux.record_inbound(_inbound("oc_a", base + 300, "ou_y"))   # 首条后 200s
    reflux.record_inbound(_inbound("oc_a", base + 5000, "ou_z"))  # 窗口外

    report = reflux.report(day.isoformat())
    assert len(report.rows) == 1
    row = report.rows[0]
    assert row.sent == 2
    assert row.inbound == 3
    assert row.responders == 3
    # 第 1 条窗口 [+100,+1900) 命中 +200/+300 两条；第 2 条窗口 [+1000,+2800) 无
    assert row.reply_within == 2
    assert row.hit_rate == pytest.approx(1.0)
    assert report.totals.sent == 2
    reflux.close()


def test_reflux_empty_day(tmp_path: Path) -> None:
    reflux = RefluxStore(tmp_path / "e.db")
    report = reflux.report("2026-01-01")
    assert report.rows == []
    assert report.totals.hit_rate == 0.0
    reflux.close()
