"""数据回流：把「发了多少」和「群里有没有反应」对上。

只统计本地能拿到的数据（不依赖飞书后台报表）：
  - outbound：MessageGateway 落库的 message_log
  - inbound ：长连接收到的群消息（RefluxStore.record_inbound）
指标：
  - sent           当日发出条数
  - inbound        当日群内他人消息数
  - responders     当日发言的不同人数
  - reply_within   发出后 30 分钟内出现的群消息数（判断"有没有人接话"）
  - hit_rate       reply_within / sent
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from matrix.models import InboundEvent

REPLY_WINDOW_SEC = 1800.0


@dataclass
class RefluxRow:
    chat_id: str
    chat_name: str = ""
    sent: int = 0
    inbound: int = 0
    responders: int = 0
    reply_within: int = 0
    hit_rate: float = 0.0


@dataclass
class RefluxReport:
    day: str
    rows: list[RefluxRow] = field(default_factory=list)

    @property
    def totals(self) -> RefluxRow:
        total = RefluxRow(chat_id="__total__", chat_name="合计")
        for r in self.rows:
            total.sent += r.sent
            total.inbound += r.inbound
            total.reply_within += r.reply_within
            total.responders += r.responders
        total.hit_rate = (total.reply_within / total.sent) if total.sent else 0.0
        return total


class RefluxStore:
    """入站消息落库 + 报表聚合。复用 data/matrix.db。"""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS inbound_log (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                ts            REAL NOT NULL,
                account_id    TEXT,
                chat_id       TEXT NOT NULL,
                sender_open_id TEXT,
                text          TEXT,
                is_mentioned  INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_inbound_chat_ts ON inbound_log(chat_id, ts);

            -- 出站流水由 CounterStore 写入；这里保证只读报表时表一定存在
            CREATE TABLE IF NOT EXISTS message_log (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                ts      REAL NOT NULL,
                account_id TEXT,
                chat_id TEXT,
                text    TEXT NOT NULL,
                blocked INTEGER NOT NULL DEFAULT 0,
                reason  TEXT
            );
            """
        )
        self._conn.commit()

    # ── 写 ──────────────────────────────────────────────────────────────────
    def record_inbound(self, event: InboundEvent) -> None:
        if not event.chat_id:
            return
        self._conn.execute(
            "INSERT INTO inbound_log(ts, account_id, chat_id, sender_open_id, text, is_mentioned)"
            " VALUES(?,?,?,?,?,?)",
            (
                event.received_at.timestamp() if event.received_at else time.time(),
                event.account_id,
                event.chat_id,
                event.sender_open_id,
                event.text,
                int(event.is_mentioned),
            ),
        )
        self._conn.commit()

    def sink(self):
        """给适配器用的同步回调。"""

        def _sink(event: InboundEvent) -> None:
            try:
                self.record_inbound(event)
            except sqlite3.Error:
                pass

        return _sink

    # ── 读 ──────────────────────────────────────────────────────────────────
    def day_bounds(self, day: str) -> tuple[float, float]:
        d = date.fromisoformat(day)
        start = datetime(d.year, d.month, d.day).timestamp()
        return start, start + 86400.0

    def report(self, day: str, chat_names: dict[str, str] | None = None) -> RefluxReport:
        start, end = self.day_bounds(day)
        chat_names = chat_names or {}

        sent_rows = self._conn.execute(
            "SELECT chat_id, COUNT(*) c FROM message_log"
            " WHERE blocked=0 AND ts>=? AND ts<? GROUP BY chat_id",
            (start, end),
        ).fetchall()
        inbound_rows = self._conn.execute(
            "SELECT chat_id, COUNT(*) c, COUNT(DISTINCT sender_open_id) u FROM inbound_log"
            " WHERE ts>=? AND ts<? GROUP BY chat_id",
            (start, end),
        ).fetchall()

        chat_ids = {r["chat_id"] for r in sent_rows} | {r["chat_id"] for r in inbound_rows}
        report = RefluxReport(day=day)
        for cid in sorted(chat_ids):
            row = RefluxRow(chat_id=cid, chat_name=chat_names.get(cid, ""))
            report.rows.append(row)

        by_chat = {r.chat_id: r for r in report.rows}
        for r in sent_rows:
            by_chat[r["chat_id"]].sent = int(r["c"])
        for r in inbound_rows:
            row = by_chat[r["chat_id"]]
            row.inbound = int(r["c"])
            row.responders = int(r["u"])

        # 发出后 REPLY_WINDOW_SEC 内出现的群消息（按事件去重，不能按消息数相加，
        # 否则间隔 45s 的连发会让窗口大量重叠，命中率算成 850% 这种假数字）
        for cid, row in by_chat.items():
            hit = self._conn.execute(
                """
                SELECT COUNT(DISTINCT i.id) c
                FROM inbound_log i
                WHERE i.chat_id = ? AND i.ts >= ? AND i.ts < ?
                  AND EXISTS (
                      SELECT 1 FROM message_log m
                      WHERE m.chat_id = i.chat_id AND m.blocked = 0
                        AND i.ts >= m.ts AND i.ts < m.ts + ?
                  )
                """,
                (cid, start, end, REPLY_WINDOW_SEC),
            ).fetchone()
            row.reply_within = int(hit["c"]) if hit else 0
            row.hit_rate = (row.reply_within / row.sent) if row.sent else 0.0
        return report

    def close(self) -> None:
        self._conn.close()
