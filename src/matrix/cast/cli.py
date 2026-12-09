"""话术投放 CLI：plan（预演）/ run（真发）/ status（看队列）。

v2 增补：
  - 多群并行：`--groups a,b,c`，群间按 `--stagger` 秒错峰
  - 分层放行：core/main/longtail + 养号期，决定今天能发多少
  - 发送前闸门：禁用词/链接/长度/相似度，blocker 直接拦
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime
from pathlib import Path

from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.api.logbus import LogBus
from matrix.api.storage import CounterStore
from matrix.cast.parser import ScriptLine, parse_script_file
from matrix.cast.runner import CastRunner
from matrix.cast.store import CastRecord, CastStore
from matrix.core.gateway import MessageGateway
from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.infra.token_manager import TokenManager
from matrix.policy.humanize import SimpleRandomDelayStrategy
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.preflight import Finding, load_guardrails, preflight
from matrix.policy.rate_limiter import RateLimiter
from matrix.policy.tiering import TierGate


# ── 小工具 ──────────────────────────────────────────────────────────────────
def parse_hhmm(value: str) -> tuple[int, int]:
    try:
        hh, mm = value.strip().split(":")
        hh_i, mm_i = int(hh), int(mm)
    except (ValueError, AttributeError) as exc:
        raise SystemExit(f"时间格式应为 HH:MM，收到「{value}」") from exc
    if not (0 <= hh_i <= 23 and 0 <= mm_i <= 59):
        raise SystemExit(f"时间超出范围：「{value}」")
    return hh_i, mm_i


def resolve_chat(config: ConfigManager, account_id: str, chat: str) -> tuple[str, str]:
    """`--chat` 可填 chat_id（oc_ 开头）或群名；群名走 profiles/<acc>/chats.json 缓存。"""
    if chat.startswith("oc_"):
        return chat, chat
    cache_path = config.get_profile_paths(account_id).root_dir / "chats.json"
    if cache_path.exists():
        mapping = json.loads(cache_path.read_text(encoding="utf-8"))
        if chat in mapping:
            return str(mapping[chat]), chat
        for name, cid in mapping.items():
            if chat in name:
                return str(cid), name
    raise SystemExit(
        f"找不到群「{chat}」对应的 chat_id。\n"
        f"先跑：python -m matrix.main chats --account {account_id}\n"
        f"或直接传 chat_id（oc_ 开头）。"
    )


def resolve_group_list(config: ConfigManager, account_id: str, raw: str) -> list[tuple[str, str]]:
    """支持 `--groups a,b,c` 或 `--chat a`。返回 [(chat_id, chat_name), ...]。"""
    items = [x.strip() for x in raw.split(",") if x.strip()]
    if not items:
        raise SystemExit("至少要给一个群")
    return [resolve_chat(config, account_id, item) for item in items]


def build_context(workspace: Path, account_id: str, need_send: bool):
    """装配最小运行环境。need_send=False 时不必有 token。"""
    config = ConfigManager(workspace_root=workspace)
    accounts = {a.account_id: a for a in config.load_accounts()}
    account = accounts.get(account_id)
    if account is None:
        raise SystemExit(f"config/accounts.yaml 里没有账号「{account_id}」")

    persona_engine = PersonaEngine(personas_dir=config.config_dir / "personas")
    persona = persona_engine.get_persona(account.persona_id)
    store = CastStore(workspace / "data" / "matrix.db")
    if not need_send:
        return account, persona, None, store

    proxies = StickyProxyPool(proxies=config.load_proxies())
    proxies.bind_account(account)
    token_mgr = TokenManager(config_manager=config, proxy_pool=proxies)
    rest = FeishuLarkRestClient(token_manager=token_mgr, proxy_pool=proxies)
    rate_limiter = RateLimiter()
    humanize = SimpleRandomDelayStrategy(
        min_delay_sec=persona.min_delay_sec, max_delay_sec=persona.max_delay_sec
    )
    adapter = FeishuLarkAdapter(
        rest_client=rest,
        humanize=humanize,
        rate_limiter=rate_limiter,
        persona_engine=persona_engine,
        proxy_pool=proxies,
    )
    adapter.register_account(account)
    gateway = MessageGateway(
        transport=adapter,
        rate_limiter=rate_limiter,
        humanize=humanize,
        counters=CounterStore(workspace / "data" / "matrix.db"),
        logbus=LogBus(),
    )
    adapter.attach_gateway(gateway)
    return account, persona, gateway, store


def _offset_for(seq: int, interval: float, jitter: float) -> float:
    offset = (seq - 1) * interval
    if jitter > 0:
        offset += ((seq * 37) % 100 / 100.0 - 0.5) * 2 * jitter * interval
    return offset


def _fmt(epoch: float) -> str:
    return datetime.fromtimestamp(epoch).strftime("%H:%M:%S")


def print_findings(findings: list[Finding], indent: str = "   ") -> None:
    for f in findings:
        icon = "✗" if f.severity == "blocker" else "!"
        print(f"{indent}{icon} 第 {f.seq} 条 [{f.kind}] {f.detail}")


# ── 子命令 ──────────────────────────────────────────────────────────────────
def cast_plan(args) -> None:
    lines = parse_script_file(args.file, keep_numbers=args.keep_numbers)
    if not lines:
        raise SystemExit("话术单为空（全是空行/注释？）")

    hh, mm = parse_hhmm(args.start)
    day = date.fromisoformat(args.date) if args.date else date.today()
    start_epoch = datetime(day.year, day.month, day.day, hh, mm).timestamp()

    account, persona, _, store = build_context(args.workspace, args.account, need_send=False)
    config = ConfigManager(workspace_root=args.workspace)
    groups = resolve_group_list(config, args.account, args.groups or args.chat)

    gate = TierGate(today=day).evaluate(
        account, already_sent=0, plan_count=len(lines), force=args.force
    )
    rules = load_guardrails(config.config_dir / "guardrails.yaml")
    report = preflight(lines, rules, gate=gate)

    print(f"账号 {account.account_id}（{account.tier} 层）→ {len(groups)} 个群")
    for i, (cid, name) in enumerate(groups):
        print(f"  · {name}（{cid}）首条 {_fmt(start_epoch + i * args.stagger)}")
    total = len(lines)
    span = (total - 1) * args.interval + (len(groups) - 1) * args.stagger
    print(
        f"话术 {total} 条 · 起始 {hh:02d}:{mm:02d} · 间隔 {args.interval:.0f}s "
        f"· 群间错峰 {args.stagger:.0f}s · 总跨度约 {span/60:.1f} 分钟"
    )
    print(f"人设 {persona.persona_id} · 限额 {persona.rate_limit.per_minute_max}/分 "
          f"{persona.rate_limit.per_hour_max}/时 {persona.rate_limit.per_day_max}/日")
    print(f"分层放行：{'✓ 可发' if gate.allowed else '✗ 不可发'} — {gate.reason}；{gate.describe()}")

    if args.interval < gate.min_interval_sec:
        print(f"⚠ 间隔 {args.interval:.0f}s 小于该层要求 {gate.min_interval_sec:.0f}s，"
              f"会被限流拦截")
    if args.interval * persona.rate_limit.per_minute_max < 60:
        print("⚠ 间隔过短：会撞「每分钟」限额，建议 ≥ "
              f"{60 / persona.rate_limit.per_minute_max:.0f}s")

    if report.findings:
        print("-" * 64)
        print(f"发送前检查：{len(report.blockers)} 个阻断 / {len(report.warnings)} 个提示")
        print_findings(report.findings)
    else:
        print("-" * 64)
        print("发送前检查：无异常")

    print("-" * 64)
    for idx, (cid, name) in enumerate(groups):
        base = start_epoch + idx * args.stagger
        print(f"[{name}]")
        for line in lines:
            ts = _fmt(base + _offset_for(line.seq, args.interval, args.jitter))
            preview = line.text if len(line.text) <= 34 else line.text[:34] + "…"
            print(f"  {ts}  {line.seq:>3}. {preview}")
    store.close()


def cast_run(args) -> None:
    lines = parse_script_file(args.file, keep_numbers=args.keep_numbers)
    if not lines:
        raise SystemExit("话术单为空")

    hh, mm = parse_hhmm(args.start)
    day = date.fromisoformat(args.date) if args.date else date.today()
    start_epoch = datetime(day.year, day.month, day.day, hh, mm).timestamp()
    if start_epoch < time.time() - 60 and not args.allow_past:
        raise SystemExit(f"起始时间 {args.start} 已经过去。确认要立刻开始请加 --allow-past")

    config = ConfigManager(workspace_root=args.workspace)
    groups = resolve_group_list(config, args.account, args.groups or args.chat)
    account, persona, gateway, store = build_context(args.workspace, args.account, need_send=True)

    # ── 闸门一：分层/养号 ───────────────────────────────────────────────────
    already = store.sent_today(account.account_id, day.isoformat())
    gate = TierGate(today=day).evaluate(
        account, already_sent=already, plan_count=len(lines) * len(groups), force=args.force
    )
    if not gate.allowed and not args.force:
        store.close()
        raise SystemExit(f"不放行：{gate.reason}（{gate.describe()}）。确认要用 --force")

    # ── 闸门二：内容检查 ────────────────────────────────────────────────────
    rules = load_guardrails(config.config_dir / "guardrails.yaml")
    report = preflight(lines, rules, gate=gate)
    if report.findings:
        print(f"发送前检查：{len(report.blockers)} 个阻断 / {len(report.warnings)} 个提示")
        print_findings(report.findings)
    if report.blockers and not args.allow_risky:
        store.close()
        raise SystemExit("存在阻断项，已停止。确认要发加 --allow-risky")

    if args.interval < gate.min_interval_sec:
        print(f"⚠ 间隔 {args.interval:.0f}s 低于该层要求 {gate.min_interval_sec:.0f}s，"
              f"超出部分会被限流拦截")

    # ── 建单 ────────────────────────────────────────────────────────────────
    records: list[CastRecord] = []
    for idx, (cid, name) in enumerate(groups):
        records.append(
            store.create_cast(
                date=day.isoformat(),
                account_id=account.account_id,
                chat_id=cid,
                chat_name=name,
                start_at=args.start,
                interval_sec=args.interval,
                lines=lines,
                start_epoch=start_epoch + idx * args.stagger,
                jitter_ratio=args.jitter,
            )
        )

    print(f"{len(records)} 个群 · 每个 {len(lines)} 条 → 共 {len(records) * len(lines)} 条")
    for r in records:
        print(f"  · {r.chat_name}（{r.chat_id}）{r.cast_id}")
    print("Ctrl+C 可随时中止（未发的标 skipped，不补发）")

    stop_event = asyncio.Event()

    async def _main() -> int:
        total_sent = total_failed = total_skipped = 0
        for r in records:
            if stop_event.is_set():
                break
            runner = CastRunner(store=store, gateway=gateway)
            summary = await runner.run(
                r.cast_id, persona=persona, stop_event=stop_event, max_wait_sec=args.max_wait
            )
            total_sent += summary.sent
            total_failed += summary.failed
            total_skipped += summary.skipped
            print(f"[{r.chat_name}] 发送 {summary.sent} / 失败 {summary.failed} / 跳过 {summary.skipped}")
            for seq, err in summary.failures:
                print(f"    ✗ 第 {seq} 条：{err}")
        print(
            f"全部完成：发送 {total_sent} / 失败 {total_failed} / 跳过 {total_skipped}"
            + ("（已中止）" if stop_event.is_set() else "")
        )
        return 0

    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        stop_event.set()
        skipped = sum(store.skip_remaining(r.cast_id) for r in records)
        print(f"\n已中止，{skipped} 条标记为 skipped")
    finally:
        store.close()


def cast_status(args) -> None:
    store = CastStore(args.workspace / "data" / "matrix.db")
    day = args.date or date.today().isoformat()
    config = ConfigManager(workspace_root=args.workspace)
    groups = resolve_group_list(config, args.account, args.groups or args.chat)

    for cid, name in groups:
        record = store.latest_cast(day, args.account, cid)
        if record is None:
            print(f"{day} {name}：没有投放记录")
            continue
        counts = store.count_by_status(record.cast_id)
        print(f"\n{name}（{cid}）· {record.cast_id} · {record.start_at} · 间隔 {record.interval_sec:.0f}s")
        print("  状态：" + " · ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        now = time.time()
        for msg in store.messages(record.cast_id):
            mark = {"sent": "✓", "failed": "✗", "skipped": "-", "pending": "…", "sending": "→"}.get(
                msg.status, "?"
            )
            state = "逾期" if msg.status == "pending" and msg.due_at < now else ""
            tail = f"  [{msg.error}]" if msg.error else ""
            preview = msg.text if len(msg.text) <= 28 else msg.text[:28] + "…"
            print(f"   {mark} {msg.seq:>3} {_fmt(msg.due_at)} {state:<3} {preview}{tail}")
    store.close()
