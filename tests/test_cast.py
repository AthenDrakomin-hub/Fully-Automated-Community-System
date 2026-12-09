"""话术投放测试：解析编号、时间轴、按序发送、失败不阻塞。"""

from __future__ import annotations

from pathlib import Path

import pytest

from matrix.cast.parser import parse_script
from matrix.cast.runner import CastRunner
from matrix.cast.store import CastStore


# ── 解析 ────────────────────────────────────────────────────────────────────
def test_parse_strips_daily_numbers() -> None:
    text = """
1. 大家早，今天先看量能
2、第二条话术
3) 第三条
4）第四条
（5）第五条
6. 第六条
# 这是注释
"""
    lines = parse_script(text)
    assert [l.text for l in lines] == [
        "大家早，今天先看量能",
        "第二条话术",
        "第三条",
        "第四条",
        "第五条",
        "第六条",
    ]
    assert [l.seq for l in lines] == [1, 2, 3, 4, 5, 6]


def test_parse_keeps_bare_numbers_in_content() -> None:
    """「3 个板块」不是编号，必须原样保留——否则就改动了你要发的话。"""
    lines = parse_script("3 个板块今天都放量了\n6 成仓位先不动")
    assert [l.text for l in lines] == ["3 个板块今天都放量了", "6 成仓位先不动"]



def test_parse_keep_numbers() -> None:
    lines = parse_script("1. 保留编号\n2. 第二条", keep_numbers=True)
    assert lines[0].text == "1. 保留编号"


def test_parse_skips_blank_and_bullets() -> None:
    lines = parse_script("\n\n- 短横线\n\n• 圆点\n")
    assert [l.text for l in lines] == ["短横线", "圆点"]


def test_parse_number_inside_sentence_is_kept() -> None:
    lines = parse_script("1. 今天我看了 3 个板块")
    assert lines[0].text == "今天我看了 3 个板块"


# ── 排期与发送 ──────────────────────────────────────────────────────────────
class _FakeGateway:
    def __init__(self, fail_on: set[int] | None = None) -> None:
        self.sent: list[str] = []
        self.fail_on = fail_on or set()
        self.calls = 0

    async def send(self, message, persona=None, idem_key=None):
        self.calls += 1
        seq = int(idem_key.split(":")[-1])
        if seq in self.fail_on:
            raise RuntimeError("模拟发送失败")
        self.sent.append(message.text)
        return {"data": {"message_id": f"om_{seq}"}}


def _store(tmp_path: Path) -> CastStore:
    return CastStore(tmp_path / "t.db")


def _seed(store: CastStore, texts: list[str], interval: float = 0.0):
    lines = parse_script("\n".join(texts))
    return store.create_cast(
        date="2026-12-10",
        account_id="acc",
        chat_id="oc_1",
        chat_name="测试群",
        start_at="09:30",
        interval_sec=interval,
        lines=lines,
        start_epoch=0.0,  # 全部已到期
    )


@pytest.mark.asyncio
async def test_runner_sends_in_order(tmp_path: Path) -> None:
    store = _store(tmp_path)
    record = _seed(store, ["一", "二", "三", "四"])
    gw = _FakeGateway()

    class _Clock:
        def __call__(self) -> float:
            return 10_000.0

    async def _no_sleep(_s: float) -> None:
        return None

    runner = CastRunner(store=store, gateway=gw, clock=_Clock(), sleeper=_no_sleep)
    summary = await runner.run(record.cast_id)

    assert summary.sent == 4
    assert summary.failed == 0
    assert gw.sent == ["一", "二", "三", "四"]
    assert store.count_by_status(record.cast_id) == {"sent": 4}


@pytest.mark.asyncio
async def test_runner_failure_does_not_block_rest(tmp_path: Path) -> None:
    store = _store(tmp_path)
    record = _seed(store, ["一", "二", "三"])
    gw = _FakeGateway(fail_on={2})

    class _Clock:
        def __call__(self) -> float:
            return 10_000.0

    async def _no_sleep(_s: float) -> None:
        return None

    runner = CastRunner(store=store, gateway=gw, clock=_Clock(), sleeper=_no_sleep)
    summary = await runner.run(record.cast_id)

    assert summary.sent == 2
    assert summary.failed == 1
    assert gw.sent == ["一", "三"]  # 第二条挂了，后面照发
    statuses = {m.seq: m.status for m in store.messages(record.cast_id)}
    assert statuses[2] == "failed"
    assert "模拟发送失败" in (store.messages(record.cast_id)[1].error or "")


@pytest.mark.asyncio
async def test_runner_respects_stop_event(tmp_path: Path) -> None:
    import asyncio

    store = _store(tmp_path)
    record = _seed(store, ["一", "二", "三", "四"])
    gw = _FakeGateway()
    stop = asyncio.Event()

    class _Clock:
        def __call__(self) -> float:
            return 10_000.0

    async def _no_sleep(_s: float) -> None:
        return None

    original_send = gw.send

    async def send_and_stop(message, persona=None, idem_key=None):
        result = await original_send(message, persona=persona, idem_key=idem_key)
        stop.set()  # 发完第一条就喊停
        return result

    gw.send = send_and_stop  # type: ignore[method-assign]

    runner = CastRunner(store=store, gateway=gw, clock=_Clock(), sleeper=_no_sleep)
    summary = await runner.run(record.cast_id, stop_event=stop)

    assert summary.sent == 1
    assert summary.stopped is True
    assert summary.skipped == 3
    counts = store.count_by_status(record.cast_id)
    assert counts.get("skipped") == 3


@pytest.mark.asyncio
async def test_runner_waits_until_due(tmp_path: Path) -> None:
    """未来排期：clock 不推进时不应发送。"""
    import asyncio

    store = _store(tmp_path)
    record = _seed(store, ["一"])
    # 把 due_at 推到很远的未来
    store._conn.execute(  # noqa: SLF001 - 测试直接改库
        "UPDATE cast_messages SET due_at=? WHERE cast_id=?",
        (99_999.0, record.cast_id),
    )
    store._conn.commit()

    gw = _FakeGateway()
    stop = asyncio.Event()

    class _Clock:
        def __call__(self) -> float:
            return 0.0

    async def _quick_sleep(_s: float) -> None:
        stop.set()  # 第一次等待就被中止

    runner = CastRunner(store=store, gateway=gw, clock=_Clock(), sleeper=_quick_sleep)
    summary = await runner.run(record.cast_id, stop_event=stop)

    assert summary.sent == 0
    assert gw.sent == []
    assert store.count_by_status(record.cast_id).get("skipped") == 1


def test_store_requeue_and_skip(tmp_path: Path) -> None:
    store = _store(tmp_path)
    record = _seed(store, ["一", "二"])
    store.mark(store.messages(record.cast_id)[0].id, "failed", error="x")
    assert store.requeue_failed(record.cast_id) == 1
    assert store.count_by_status(record.cast_id)["pending"] == 2
    assert store.skip_remaining(record.cast_id) == 2
    assert store.count_by_status(record.cast_id)["skipped"] == 2


def test_due_offset_matches_interval(tmp_path: Path) -> None:
    store = _store(tmp_path)
    lines = parse_script("\n".join(["一", "二", "三"]))
    record = store.create_cast(
        date="2026-12-10",
        account_id="acc",
        chat_id="oc_1",
        chat_name="g",
        start_at="09:30",
        interval_sec=30.0,
        lines=lines,
        start_epoch=1000.0,
    )
    dues = [m.due_at for m in store.messages(record.cast_id)]
    assert dues == [1000.0, 1030.0, 1060.0]
