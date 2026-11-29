"""Matrix daemon entrypoint tailored for native Windows 11 asyncio."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from matrix.adapters.feishu_lark import FeishuLarkAdapter
from matrix.adapters.lark_rest import FeishuLarkRestClient
from matrix.agents.worker import AntigravityAgentFactory, DryRunMockAgentFactory
from matrix.core.orchestrator import MatrixOrchestrator
from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.infra.token_manager import TokenManager
from matrix.policy.humanize import SimpleRandomDelayStrategy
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
    adapter = FeishuLarkAdapter(
        rest_client=rest_client,
        humanize=humanize,
        rate_limiter=rate_limiter,
        persona_engine=persona_engine,
    )
    for acc in accounts:
        adapter.register_account(acc)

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
    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("MATRIX_LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(run_matrix(workspace_root=args.workspace, dry_run=args.dry_run))


if __name__ == "__main__":
    cli_entry()
