"""Custom Antigravity SDK tools wrapping BaseAdapter actions with ToolContext."""

from __future__ import annotations

from typing import Any, Callable

from matrix.adapters.base import BaseAdapter
from matrix.models import OutboundMessage


def build_bridge_tools(
    adapter: BaseAdapter,
    default_account_id: str,
    default_chat_id: str,
) -> list[Callable[..., Any]]:
    """Create account-scoped Antigravity custom tool callables."""

    async def send_group_message(
        text: str,
        chat_id: str = default_chat_id,
        reply_to_message_id: str | None = None,
        ctx: Any = None,
    ) -> str:
        """Send a natural group message or reply via the isolated Feishu/Lark adapter.

        Args:
            text: Message text to send.
            chat_id: Target Feishu/Lark chat_id.
            reply_to_message_id: Optional message_id to reply to.
            ctx: Injected Antigravity ToolContext (optional).
        """
        account_id = default_account_id
        if ctx is not None and hasattr(ctx, "get_state"):
            account_id = str(ctx.get_state("account_id", default_account_id))
        result = await adapter.send_message(
            OutboundMessage(
                account_id=account_id,
                chat_id=chat_id,
                text=text,
                reply_to_message_id=reply_to_message_id,
            )
        )
        return f"sent:{result}"

    async def react_emoji(
        message_id: str,
        emoji_type: str = "THUMBSUP",
        ctx: Any = None,
    ) -> str:
        """React to a group message with a Feishu/Lark emoji instead of sending text.

        Args:
            message_id: Target message ID.
            emoji_type: Feishu/Lark emoji enum key, e.g. THUMBSUP, SMILE, OK.
            ctx: Injected Antigravity ToolContext (optional).
        """
        account_id = default_account_id
        if ctx is not None and hasattr(ctx, "get_state"):
            account_id = str(ctx.get_state("account_id", default_account_id))
        result = await adapter.react_emoji(account_id, message_id, emoji_type)
        return f"reacted:{result}"

    return [send_group_message, react_emoji]
