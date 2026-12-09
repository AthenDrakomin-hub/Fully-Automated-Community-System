"""Antigravity SDK lifecycle hooks enforcing pre-send anti-risk checks."""

from __future__ import annotations

from typing import Any, Callable

from matrix.models import AccountSpec, PersonaSpec
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.rate_limiter import RateLimiter


def build_anti_risk_hook(
    account: AccountSpec,
    persona: PersonaSpec,
    persona_engine: PersonaEngine,
    rate_limiter: RateLimiter,
) -> Callable[..., Any]:
    """Build a @hooks.pre_tool_call_decide handler guarding outbound bridge tools."""
    from google.antigravity import types
    from google.antigravity.hooks import hooks

    @hooks.pre_tool_call_decide
    async def anti_risk_pre_tool(data: types.ToolCall) -> types.HookResult:
        if data.name not in {"send_group_message", "react_emoji"}:
            return types.HookResult(allow=True)

        if not persona_engine.is_within_active_hours(account, persona):
            return types.HookResult(
                allow=False,
                reason=f"Account {account.account_id} is outside active hours ({account.timezone}).",
            )

        args = getattr(data, "arguments", {}) or {}
        chat_id = str(args.get("chat_id", "default_chat"))
        # 只判不扣：配额由 MessageGateway 统一扣减，避免一条消息扣两次
        decision = rate_limiter.check_only(
            account.account_id, chat_id, persona.rate_limit
        )
        if not decision.allowed:
            return types.HookResult(
                allow=False,
                reason=f"Blocked by rate limiter ({decision.reason}), retry after {decision.retry_after_sec:.1f}s.",
            )
        return types.HookResult(allow=True)

    return anti_risk_pre_tool
