"""话术单解析：把「每天贴的一段编号文本」变成有序消息列表。

约定（怎么贴都能认）：
    1. 大家早，今天先看量能
    2、第二条
    3) 第三条
    - 也可以用短横线
    # 这一行是注释，不会发
    空行忽略

默认剥掉行首编号/项目符号——编号只是给你排序用的，不该发到群里。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 行首编号：1.  1、  1)  1）  1．  （1）  [1]  ①
_NUMBERED = re.compile(
    r"^\s*(?:[（(\[]?\s*\d+\s*[)）\].、．:：]|[\u2460-\u2473])\s*"
)
_BULLET = re.compile(r"^\s*[-*•·]\s+")
_COMMENT = re.compile(r"^\s*#")


@dataclass(frozen=True, slots=True)
class ScriptLine:
    seq: int
    text: str
    raw: str


def parse_script(raw_text: str, keep_numbers: bool = False) -> list[ScriptLine]:
    """按行切分话术。每个非空非注释行 = 一条消息，seq 从 1 开始。"""
    out: list[ScriptLine] = []
    for line in raw_text.splitlines():
        if not line.strip() or _COMMENT.match(line):
            continue
        stripped = line.strip()
        body = stripped
        if not keep_numbers:
            body = _NUMBERED.sub("", body)
            body = _BULLET.sub("", body)
            body = body.lstrip()
        if not body:
            continue
        out.append(ScriptLine(seq=len(out) + 1, text=body, raw=line))
    return out


def parse_script_file(path, keep_numbers: bool = False) -> list[ScriptLine]:
    from pathlib import Path

    return parse_script(Path(path).read_text(encoding="utf-8"), keep_numbers=keep_numbers)
