"""Multi-agent /swarm & SubagentConfig coordinator for matrix community campaigns."""

from __future__ import annotations

import uuid
from typing import Any

from matrix.models import AccountSpec, InboundEvent
from matrix.scheduler.dispatcher import MatrixDispatcher


def build_swarm_coordinator_config(api_key: str) -> Any:
    """Construct a hierarchical LocalAgentConfig for campaign decomposition (/swarm style)."""
    from google.antigravity import LocalAgentConfig, types

    content_planner = types.SubagentConfig(
        name="content_planner",
        description="Adapts high-level campaign goals into region/persona-specific talking points.",
        capabilities=types.SubagentCapabilities(
            agent_behavior=types.AgentBehavior.AUTONOMOUS,
        ),
    )
    risk_auditor = types.SubagentConfig(
        name="risk_auditor",
        description="Reviews proposed talking points for similarity, spam triggers, and platform compliance.",
        capabilities=types.SubagentCapabilities(
            agent_behavior=types.AgentBehavior.AUTONOMOUS,
        ),
    )
    return LocalAgentConfig(
        api_key=api_key,
        subagents=[content_planner, risk_auditor],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            max_subagent_depth=2,
            allowed_subagents=["content_planner", "risk_auditor"],
            agent_behavior=types.AgentBehavior.AUTONOMOUS,
        ),
        system_instructions=(
            "You are the Matrix Swarm Coordinator. Decompose campaign objectives into "
            "safe, varied per-account community interactions using content_planner and risk_auditor."
        ),
    )


async def plan_matrix_campaign(
    dispatcher: MatrixDispatcher,
    accounts: list[AccountSpec],
    chat_targets: dict[str, str],
    campaign_brief: str,
) -> int:
    """Shard a high-level campaign brief into per-(account_id, chat_id) queued tasks."""
    enqueued = 0
    for account in accounts:
        if not account.enabled:
            continue
        chat_id = chat_targets.get(account.account_id)
        if not chat_id:
            continue
        event = InboundEvent(
            event_id=f"swarm-{uuid.uuid4().hex[:10]}",
            account_id=account.account_id,
            region=account.region,
            chat_id=chat_id,
            message_id="",
            sender_open_id="swarm_coordinator",
            text=f"[Campaign Directive] {campaign_brief}",
            is_mentioned=True,
            priority=5,
        )
        await dispatcher.enqueue(event)
        enqueued += 1
    return enqueued
