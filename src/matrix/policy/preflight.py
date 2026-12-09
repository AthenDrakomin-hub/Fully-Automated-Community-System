"""发送前闸门：在发给平台之前，先把「可能已经被风控盯上」的文案筛出来。

只提示、不改写：所有 finding 都交给 `cast plan` / `cast run` 决定拦还是放行。
默认策略是「有 blocker 就不发」，warning 只提示。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from matrix.cast.parser import ScriptLine
from matrix.policy.tiering import GateDecision

LINK_RE = re.compile(r"https?://|www\.|t\.me/|\.com\b", re.IGNORECASE)

DEFAULT_GUARDRAILS = {
    "banned_patterns": [
        "保证收益",
        "稳赚",
        "内幕",
        "包赚",
        "带你回本",
        "零风险",
    ],
    "max_length": 800,
    "min_length": 4,
    "max_links_per_message": 1,
    "max_emoji_per_message": 8,
    "similarity_alert": 0.85,
}


@dataclass(frozen=True, slots=True)
class Finding:
    seq: int
    kind: str  # banned | similar | too_long | too_short | links | emoji
    severity: str  # blocker | warning
    detail: str


@dataclass
class PreflightReport:
    findings: list[Finding] = field(default_factory=list)

    @property
    def blockers(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "blocker"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.blockers

    def by_seq(self) -> dict[int, list[Finding]]:
        out: dict[int, list[Finding]] = {}
        for f in self.findings:
            out.setdefault(f.seq, []).append(f)
        return out


def load_guardrails(path: Path | None) -> dict:
    rules = dict(DEFAULT_GUARDRAILS)
    if path is not None and path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict):
            rules.update(raw)
    return rules


def _bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"\s+", "", text)
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)} or {cleaned}


def similarity(a: str, b: str) -> float:
    """字符二元组 Jaccard。对中文短句比编辑距离更稳，且 O(n)。"""
    sa, sb = _bigrams(a), _bigrams(b)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    return inter / len(sa | sb)


def preflight(
    lines: list[ScriptLine],
    rules: dict | None = None,
    gate: GateDecision | None = None,
) -> PreflightReport:
    rules = rules or DEFAULT_GUARDRAILS
    report = PreflightReport()
    banned = [str(p) for p in rules.get("banned_patterns", [])]
    max_len = int(rules.get("max_length", 800))
    min_len = int(rules.get("min_length", 4))
    max_links = int(rules.get("max_links_per_message", 1))
    max_emoji = int(rules.get("max_emoji_per_message", 8))
    sim_threshold = float(rules.get("similarity_alert", 0.85))

    for line in lines:
        text = line.text

        for pattern in banned:
            if pattern and pattern in text:
                report.findings.append(
                    Finding(line.seq, "banned", "blocker", f"命中禁用表述「{pattern}」")
                )

        if len(text) > max_len:
            report.findings.append(
                Finding(line.seq, "too_long", "warning", f"长度 {len(text)} 超过 {max_len}")
            )
        if len(text) < min_len:
            report.findings.append(
                Finding(line.seq, "too_short", "warning", f"长度 {len(text)} 少于 {min_len}")
            )

        links = len(LINK_RE.findall(text))
        if links > max_links:
            report.findings.append(
                Finding(line.seq, "links", "blocker", f"含 {links} 个链接，上限 {max_links}")
            )
        elif links and gate is not None and not gate.allow_links:
            report.findings.append(
                Finding(line.seq, "links", "blocker", "当前层级/养号期不允许带链接")
            )

        emojis = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text))
        if emojis > max_emoji:
            report.findings.append(
                Finding(line.seq, "emoji", "warning", f"表情 {emojis} 个，偏多")
            )

        if gate is not None and not gate.allow_long and len(text) > 80:
            report.findings.append(
                Finding(line.seq, "too_long", "blocker", "该层不适合发长文（>80 字）")
            )

    # 两两相似度（同一批话术内部）
    for i, a in enumerate(lines):
        for b in lines[i + 1 :]:
            score = similarity(a.text, b.text)
            if score >= sim_threshold:
                report.findings.append(
                    Finding(
                        a.seq,
                        "similar",
                        "warning",
                        f"与第 {b.seq} 条相似度 {score:.0%}，建议改写",
                    )
                )
    return report
