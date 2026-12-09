"""话术单持久化：一次投放 = 一个 cast，每条话术一行，带状态机。

状态：pending → sending → sent / failed / skipped
落 data/matrix.db，进程重启后队列不丢，可继续。
"""

from __future__ import annotations

import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from matrix.cast.parser import ScriptLine


@dataclass(slots=True)
class CastRecord:
    cast_id: str
    date: str
    account_id: str
    chat_id: str
    chat_name: str
    start_at: str
    interval_sec: float
    created_at: float


@dataclass(slots=True)
class CastMessage:
    id: int
    cast_id: str
    seq: int
    text: str
    due_at: float
    status: str
    sent_at: float | None
    error: str | None
    message_id: str | None


class CastStore:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS casts (
                cast_id      TEXT PRIMARY KEY,
                date         TEXT NOT NULL,
                account_id   TEXT NOT NULL,
                chat_id      TEXT NOT NULL,
                chat_name    TEXT DEFAULT '',
                start_at     TEXT NOT NULL,
                interval_sec REAL NOT NULL,
                created_at   REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS cast_messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                cast_id    TEXT NOT NULL,
                seq        INTEGER NOT NULL,
                text       TEXT NOT NULL,
                due_at     REAL NOT NULL,
                status     TEXT NOT NULL DEFAULT 'pending',
                sent_at    REAL,
                error      TEXT,
                message_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_cast_messages_cast ON cast_messages(cast_id, seq);
            """
        )
        self._conn.commit()

    # ── 建单 ────────────────────────────────────────────────────────────────
    def create_cast(
        self,
        date: str,
        account_id: str,
        chat_id: str,
        chat_name: str,
        start_at: str,
        interval_sec: float,
        lines: list[ScriptLine],
        start_epoch: float,
        jitter_ratio: float = 0.0,
    ) -> CastRecord:
        cast_id = f"cast_{uuid.uuid4().hex[:10]}"
        now = time.time()
        self._conn.execute(
            "INSERT INTO casts(cast_id,date,account_id,chat_id,chat_name,start_at,interval_sec,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (cast_id, date, account_id, chat_id, chat_name, start_at, interval_sec, now),
        )

        cursor = start_epoch
        rows = []
        for line in lines:
            if jitter_ratio > 0:
                # 用序号做确定性抖动，重排同一次不漂移
                wobble = ((line.seq * 37) % 100 / 100.0 - 0.5) * 2 * jitter_ratio * interval_sec
                rows.append((cast_id, line.seq, line.text, cursor + wobble))
            else:
                rows.append((cast_id, line.seq, line.text, cursor))
            cursor += interval_sec

        self._conn.executemany(
            "INSERT INTO cast_messages(cast_id,seq,text,due_at) VALUES(?,?,?,?)", rows
        )
        self._conn.commit()
        return CastRecord(
            cast_id, date, account_id, chat_id, chat_name, start_at, interval_sec, now
        )

    # ── 查询 ────────────────────────────────────────────────────────────────
    def get_cast(self, cast_id: str) -> CastRecord | None:
        row = self._conn.execute(
            "SELECT * FROM casts WHERE cast_id=?", (cast_id,)
        ).fetchone()
        return _cast_from_row(row) if row else None

    def messages(self, cast_id: str, status: str | None = None) -> list[CastMessage]:
        sql = "SELECT * FROM cast_messages WHERE cast_id=?"
        params: list = [cast_id]
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY seq ASC"
        return [_msg_from_row(r) for r in self._conn.execute(sql, params).fetchall()]

    def latest_cast(self, date: str, account_id: str, chat_id: str) -> CastRecord | None:
        row = self._conn.execute(
            "SELECT * FROM casts WHERE date=? AND account_id=? AND chat_id=?"
            " ORDER BY created_at DESC LIMIT 1",
            (date, account_id, chat_id),
        ).fetchone()
        return _cast_from_row(row) if row else None

    def casts_on(self, day: str) -> list[CastRecord]:
        rows = self._conn.execute(
            "SELECT * FROM casts WHERE date=? ORDER BY created_at ASC", (day,)
        ).fetchall()
        return [_cast_from_row(r) for r in rows]

    def pending_before(self, cast_id: str, now: float) -> list[CastMessage]:
        return [
            _msg_from_row(r)
            for r in self._conn.execute(
                "SELECT * FROM cast_messages WHERE cast_id=? AND status='pending' AND due_at<=?"
                " ORDER BY seq ASC",
                (cast_id, now),
            ).fetchall()
        ]

    def count_by_status(self, cast_id: str) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT status, COUNT(*) c FROM cast_messages WHERE cast_id=? GROUP BY status",
            (cast_id,),
        ).fetchall()
        return {r["status"]: r["c"] for r in rows}

    def sent_today(self, account_id: str, day: str) -> int:
        """该账号在指定日期已成功发出的条数（跨所有群），用于分层名额判定。"""
        row = self._conn.execute(
            "SELECT COUNT(*) c FROM cast_messages m JOIN casts c ON c.cast_id = m.cast_id"
            " WHERE c.account_id=? AND c.date=? AND m.status='sent'",
            (account_id, day),
        ).fetchone()
        return int(row["c"]) if row else 0

    # ── 状态迁移 ────────────────────────────────────────────────────────────
    def mark(self, msg_id: int, status: str, error: str | None = None, message_id: str | None = None) -> None:
        if status == "sent":
            self._conn.execute(
                "UPDATE cast_messages SET status=?, sent_at=?, error=NULL, message_id=? WHERE id=?",
                (status, time.time(), message_id, msg_id),
            )
        else:
            self._conn.execute(
                "UPDATE cast_messages SET status=?, error=? WHERE id=?",
                (status, error, msg_id),
            )
        self._conn.commit()

    def skip_remaining(self, cast_id: str, reason: str = "手动中止") -> int:
        cur = self._conn.execute(
            "UPDATE cast_messages SET status='skipped', error=? WHERE cast_id=? AND status='pending'",
            (reason, cast_id),
        )
        self._conn.commit()
        return cur.rowcount

    def requeue_failed(self, cast_id: str) -> int:
        cur = self._conn.execute(
            "UPDATE cast_messages SET status='pending', error=NULL WHERE cast_id=? AND status='failed'",
            (cast_id,),
        )
        self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        self._conn.close()


def _cast_from_row(row: sqlite3.Row) -> CastRecord:
    return CastRecord(
        cast_id=row["cast_id"],
        date=row["date"],
        account_id=row["account_id"],
        chat_id=row["chat_id"],
        chat_name=row["chat_name"] or "",
        start_at=row["start_at"],
        interval_sec=float(row["interval_sec"]),
        created_at=float(row["created_at"]),
    )


def _msg_from_row(row: sqlite3.Row) -> CastMessage:
    return CastMessage(
        id=row["id"],
        cast_id=row["cast_id"],
        seq=row["seq"],
        text=row["text"],
        due_at=float(row["due_at"]),
        status=row["status"],
        sent_at=row["sent_at"],
        error=row["error"],
        message_id=row["message_id"],
    )
