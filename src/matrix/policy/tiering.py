"""账号分层与生命周期：决定「这个号今天能不能发、最多发几条、隔多久发」。

为什么不是纯标签：分层必须影响调度行为，否则只是给人看的备注。

    core      必发、可长文、可带引导   → 每天
    main      铺量、短句、隔天         → 隔天
    longtail  只做氛围、不主动发言     → 禁发（daily_max=0）

养号期（onboarded_at 距今 < warmup_days）：名额压到 5 条/天、间隔 ≥90s、不许带链接。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from matrix.models import AccountSpec

WARMUP_DAYS = 7
WARMUP_DAILY_MAX = 5
WARMUP_MIN_INTERVAL = 90.0
WARMUP_ALLOW_LINKS = False


@dataclass(frozen=True, slots=True)
class TierRule:
    daily_max: int
    min_interval_sec: float
    cadence: str  # daily | alternate | silent
    allow_links: bool
    allow_long: bool


TIER_RULES: dict[str, TierRule] = {
    "core": TierRule(daily_max=40, min_interval_sec=20.0, cadence="daily", allow_links=True, allow_long=True),
    "main": TierRule(daily_max=15, min_interval_sec=40.0, cadence="alternate", allow_links=False, allow_long=True),
    "longtail": TierRule(daily_max=0, min_interval_sec=120.0, cadence="silent", allow_links=False, allow_long=False),
}


@dataclass(frozen=True, slots=True)
class GateDecision:
    allowed: bool
    reason: str
    daily_max: int
    min_interval_sec: float
    allow_links: bool
    allow_long: bool
    warmup: bool

    def describe(self) -> str:
        tag = "养号期" if self.warmup else "正常"
        return f"{tag} 上限 {self.daily_max} 条/天，间隔 ≥{self.min_interval_sec:.0f}s"


class TierGate:
    """把「账号分层 + 养号期 + 今日已发」合成一个放行判定。"""

    def __init__(self, warmup_days: int = WARMUP_DAYS, today: date | None = None) -> None:
        self._warmup_days = warmup_days
        self._today = today

    def evaluate(
        self,
        account: AccountSpec,
        already_sent: int,
        plan_count: int = 0,
        force: bool = False,
    ) -> GateDecision:
        rule = TIER_RULES.get(account.tier, TIER_RULES["main"])
        today = self._today or date.today()
        warmup = self._in_warmup(account, today)

        daily_max = rule.daily_max
        min_interval = rule.min_interval_sec
        allow_links = rule.allow_links
        allow_long = rule.allow_long
        if warmup:
            daily_max = min(daily_max, WARMUP_DAILY_MAX) if daily_max else WARMUP_DAILY_MAX
            min_interval = max(min_interval, WARMUP_MIN_INTERVAL)
            allow_links = WARMUP_ALLOW_LINKS

        if rule.cadence == "silent":
            return GateDecision(
                False, "该层不主动发言（longtail 只做互动）", 0, min_interval,
                False, False, warmup,
            )
        if rule.cadence == "alternate" and not warmup and not force:
            if today.toordinal() % 2 == 0:
                return GateDecision(
                    False, "该层隔天发；今天轮到休息（用 --force 可覆盖）",
                    daily_max, min_interval, allow_links, allow_long, warmup,
                )

        remaining = daily_max - already_sent
        if remaining <= 0:
            return GateDecision(
                False, f"今日名额已用完（{already_sent}/{daily_max}）",
                0, min_interval, allow_links, allow_long, warmup,
            )
        if plan_count > remaining:
            return GateDecision(
                False, f"本次计划 {plan_count} 条超出剩余名额 {remaining} 条",
                remaining, min_interval, allow_links, allow_long, warmup,
            )
        return GateDecision(
            True, f"剩余 {remaining} 条", remaining, min_interval,
            allow_links, allow_long, warmup,
        )

    # ── 内部 ────────────────────────────────────────────────────────────────
    def _in_warmup(self, account: AccountSpec, today: date) -> bool:
        if not account.onboarded_at:
            return False
        try:
            started = date.fromisoformat(account.onboarded_at)
        except ValueError:
            return False
        return (today - started).days < self._warmup_days
