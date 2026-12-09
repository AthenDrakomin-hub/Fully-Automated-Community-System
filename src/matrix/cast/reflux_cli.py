"""`matrix reflux`：看板块效应——发了多少、群里有没有人接。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from matrix.reflux import RefluxStore


def reflux_report(workspace: Path, day: str | None = None, chat_names: dict[str, str] | None = None) -> None:
    store = RefluxStore(workspace / "data" / "matrix.db")
    target = day or date.today().isoformat()
    report = store.report(target, chat_names=chat_names)
    store.close()

    if not report.rows:
        print(f"{target} 没有投放或入站记录")
        return

    print(f"{target} 数据回流")
    header = f"{'群':<22}{'发出':>6}{'群消息':>8}{'发言人':>8}{'30min接话':>11}{'命中率':>9}"
    print(header)
    print("-" * len(header.encode("gbk", errors="ignore")))
    for row in report.rows:
        name = row.chat_name or row.chat_id
        print(
            f"{name:<22}{row.sent:>6}{row.inbound:>8}{row.responders:>8}"
            f"{row.reply_within:>11}{row.hit_rate:>8.0%}"
        )
    total = report.totals
    print("-" * 64)
    print(
        f"{'合计':<22}{total.sent:>6}{total.inbound:>8}{total.responders:>8}"
        f"{total.reply_within:>11}{total.hit_rate:>8.0%}"
    )
