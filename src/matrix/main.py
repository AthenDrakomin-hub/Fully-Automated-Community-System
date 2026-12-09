"""Matrix daemon entrypoint tailored for native Windows 11 asyncio."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from matrix.api.logbus import LogBus
from matrix.api.storage import CounterStore
from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.agents.worker import AntigravityAgentFactory, DryRunMockAgentFactory
from matrix.core.gateway import MessageGateway
from matrix.core.orchestrator import MatrixOrchestrator
from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.infra.token_manager import TokenManager
from matrix.policy.humanize import SimpleRandomDelayStrategy
from matrix.reflux import RefluxStore
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.rate_limiter import RateLimiter
from matrix.scheduler.dispatcher import MatrixDispatcher

logger = logging.getLogger("matrix.main")


async def run_matrix(workspace_root: Path, dry_run: bool = False) -> None:
    """Bootstrap isolated profiles, sticky proxies, adapters, scheduler, and LRU orchestrator."""
    load_dotenv(workspace_root / ".env")

    config_mgr = ConfigManager(workspace_root=workspace_root)
    proxies = config_mgr.load_proxies()
    accounts = config_mgr.load_accounts()

    proxy_pool = StickyProxyPool(proxies=proxies)
    account_map = {}
    for acc in accounts:
        bound_proxy = proxy_pool.bind_account(acc)
        config_mgr.sync_account_env_snapshot(acc, bound_proxy)
        account_map[acc.account_id] = acc

    token_mgr = TokenManager(config_manager=config_mgr, proxy_pool=proxy_pool)
    persona_engine = PersonaEngine(personas_dir=config_mgr.config_dir / "personas")
    rate_limiter = RateLimiter()
    humanize = SimpleRandomDelayStrategy(min_delay_sec=1.0, max_delay_sec=3.0)

    rest_client = FeishuLarkRestClient(token_manager=token_mgr, proxy_pool=proxy_pool)
    reflux = RefluxStore(workspace_root / "data" / "matrix.db")
    adapter = FeishuLarkAdapter(
        rest_client=rest_client,
        humanize=humanize,
        rate_limiter=rate_limiter,
        persona_engine=persona_engine,
        proxy_pool=proxy_pool,
        inbound_sink=reflux.sink(),
    )
    for acc in accounts:
        adapter.register_account(acc)

    # 唯一出站口：去重 → 配额 → 拟人延迟 → 发送 → 计数落库
    counters = CounterStore(workspace_root / "data" / "matrix.db")
    logbus = LogBus()
    logbus.bind_loop(asyncio.get_running_loop())
    gateway = MessageGateway(
        transport=adapter,
        rate_limiter=rate_limiter,
        humanize=humanize,
        counters=counters,
        logbus=logbus,
    )
    adapter.attach_gateway(gateway)

    agent_factory = (
        DryRunMockAgentFactory()
        if dry_run
        else AntigravityAgentFactory(
            adapter=adapter,
            persona_engine=persona_engine,
            rate_limiter=rate_limiter,
        )
    )

    orchestrator = MatrixOrchestrator(
        accounts=account_map,
        config_manager=config_mgr,
        persona_engine=persona_engine,
        adapter=adapter,
        agent_factory=agent_factory,
        humanize=humanize,
        lru_capacity=int(os.getenv("MATRIX_LRU_CAPACITY", "128")),
        idle_ttl_sec=float(os.getenv("MATRIX_LRU_IDLE_TTL_SECONDS", "900")),
    )

    dispatcher = MatrixDispatcher(
        handler=orchestrator.handle_event,
        max_concurrency=int(os.getenv("MATRIX_MAX_CONCURRENT_AGENTS", "20")),
    )
    adapter.on_event(dispatcher.enqueue)

    await orchestrator.start()
    await dispatcher.start()

    if dry_run:
        logger.info(
            "Dry-run bootstrap succeeded: accounts=%d, profiles_dir=%s",
            len(account_map),
            config_mgr.profiles_dir,
        )
        await dispatcher.stop(drain=True)
        await orchestrator.stop()
        return

    await adapter.start()
    logger.info("Matrix daemon running on Windows 11 with %d accounts.", len(account_map))
    try:
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        logger.info("Shutting down matrix daemon...")
    finally:
        await adapter.stop()
        await dispatcher.stop(drain=True)
        await orchestrator.stop()


def serve(workspace_root: Path, host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动控制面（FastAPI）。前端 dev 走 vite proxy，生产走 dist 静态托管。"""
    import uvicorn

    from matrix.api.app import create_app

    static_dir = workspace_root / "frontend" / "dist"
    app = create_app(workspace_root=workspace_root, static_dir=static_dir)
    logger.info(
        "控制面启动 http://%s:%d （静态资源：%s）",
        host,
        port,
        "已挂载" if static_dir.exists() else "未构建",
    )
    uvicorn.run(app, host=host, port=port, log_level=os.getenv("MATRIX_LOG_LEVEL", "info").lower())


def cli_entry() -> None:
    parser = argparse.ArgumentParser(description="Feishu & Lark Anti-Risk Agent Matrix")
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Workspace root containing config/ and profiles/",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configs, isolate profiles/, and exit cleanly.",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start the control-plane API (FastAPI + uvicorn).",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    sub = parser.add_subparsers(dest="command")

    auth_parser = sub.add_parser("auth", help="User OAuth 首次授权")
    auth_parser.add_argument("--account", required=True, help="config/accounts.yaml 里的 account_id")
    auth_parser.add_argument("--port", type=int, default=8787, help="本地回调端口")
    auth_parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")

    # ── 话术投放 ────────────────────────────────────────────────────────────
    cast_parser = sub.add_parser("cast", help="话术投放（按编号顺序定时发送）")
    cast_sub = cast_parser.add_subparsers(dest="cast_command")

    def _cast_common(p: argparse.ArgumentParser, need_send: bool) -> None:
        p.add_argument("--account", required=True, help="发送用的账号 ID")
        p.add_argument("--chat", help="单个群：群名或 chat_id（oc_ 开头）")
        p.add_argument("--groups", help="多个群，逗号分隔（群名或 chat_id），与 --chat 二选一")
        p.add_argument("--stagger", type=float, default=120.0, help="群与群之间错峰秒数")
        p.add_argument("--start", required=True, help="开群时间，如 09:30")
        p.add_argument("--interval", type=float, default=30.0, help="两条之间的基础间隔秒数")
        p.add_argument("--date", help="投放日期 YYYY-MM-DD，默认今天")
        p.add_argument("--jitter", type=float, default=0.0, help="间隔抖动比例，如 0.2 表示 ±20%%")
        p.add_argument("--keep-numbers", action="store_true", help="保留话术行首编号")
        p.add_argument("--force", action="store_true", help="忽略分层/隔天/名额限制")
        if need_send:
            p.add_argument("--allow-past", action="store_true", help="起始时间已过则立刻开始")
            p.add_argument("--allow-risky", action="store_true", help="忽略发送前检查的阻断项")
            p.add_argument("--max-wait", type=float, default=None, help="单条最长等待秒数，超时停止")

    plan_parser = cast_sub.add_parser("plan", help="预演时间轴，不发送")
    plan_parser.add_argument("--file", required=True, help="话术文本文件")
    _cast_common(plan_parser, need_send=False)

    run_parser = cast_sub.add_parser("run", help="按时间轴真实发送")
    run_parser.add_argument("--file", required=True, help="话术文本文件")
    _cast_common(run_parser, need_send=True)

    status_parser = cast_sub.add_parser("status", help="查看当天投放队列")
    status_parser.add_argument("--account", required=True)
    status_parser.add_argument("--chat", help="单个群")
    status_parser.add_argument("--groups", help="多个群，逗号分隔")
    status_parser.add_argument("--date", help="YYYY-MM-DD，默认今天")
    status_parser.add_argument("--stagger", type=float, default=0.0)
    status_parser.add_argument("--interval", type=float, default=30.0)
    status_parser.add_argument("--start", default="00:00")
    status_parser.add_argument("--jitter", type=float, default=0.0)
    status_parser.add_argument("--keep-numbers", action="store_true")
    status_parser.add_argument("--force", action="store_true")

    chats_parser = sub.add_parser("chats", help="列出账号所在群，缓存群名→chat_id")
    chats_parser.add_argument("--account", required=True)

    reflux_parser = sub.add_parser("reflux", help="数据回流：发出量 vs 群内反应")
    reflux_parser.add_argument("--date", help="YYYY-MM-DD，默认今天")
    reflux_parser.add_argument("--account", help="只看某账号（可选）")

    args, _unknown = parser.parse_known_args()

    logging.basicConfig(
        level=os.getenv("MATRIX_LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    if args.command == "auth":
        from matrix.cli.auth import load_account, login
        from matrix.infra.config_manager import ConfigManager

        cm = ConfigManager(workspace_root=args.workspace)
        account = load_account(cm, args.account)
        asyncio.run(
            login(account, cm, port=args.port, open_browser=not args.no_browser)
        )
        return

    if args.command == "cast":
        from matrix.cast import cli as cast_cli

        sub_cmd = getattr(args, "cast_command", None)
        if sub_cmd == "plan":
            cast_cli.cast_plan(args)
        elif sub_cmd == "run":
            cast_cli.cast_run(args)
        elif sub_cmd == "status":
            cast_cli.cast_status(args)
        else:
            cast_parser.print_help()
        return

    if args.command == "reflux":
        from matrix.cast.reflux_cli import reflux_report

        reflux_report(args.workspace, day=args.date)
        return

    if args.command == "chats":
        from matrix.cast.chats import list_chats

        asyncio.run(list_chats(args.workspace, args.account))
        return

    if args.serve:
        serve(args.workspace, host=args.host, port=args.port)
        return

    asyncio.run(run_matrix(workspace_root=args.workspace, dry_run=args.dry_run))


if __name__ == "__main__":
    cli_entry()
