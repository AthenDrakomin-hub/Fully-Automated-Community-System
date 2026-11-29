"""Pure Python aiohttp REST client for Feishu (CN) and Lark (Global) OpenAPI."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

from matrix.infra.proxy_pool import StickyProxyPool
from matrix.infra.token_manager import TokenManager
from matrix.models import AccountSpec, OutboundMessage


class LarkRestError(RuntimeError):
    """Raised when Feishu/Lark REST API returns an error response."""

    def __init__(self, status: int, code: int | None, message: str) -> None:
        super().__init__(f"Lark REST error status={status}, code={code}: {message}")
        self.status = status
        self.code = code
        self.message = message


class FeishuLarkRestClient:
    """Executes REST calls using isolated per-account User OAuth tokens and sticky proxies."""

    def __init__(
        self,
        token_manager: TokenManager,
        proxy_pool: StickyProxyPool,
        timeout_sec: float = 20.0,
    ) -> None:
        self._tokens = token_manager
        self._proxies = proxy_pool
        self._timeout = aiohttp.ClientTimeout(total=timeout_sec)
        self._session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
            self._session = None

    async def send_message(
        self,
        account: AccountSpec,
        message: OutboundMessage,
    ) -> dict[str, Any]:
        """Send or reply to a message via Feishu/Lark IM v1 API using User OAuth token."""
        if message.reply_to_message_id:
            path = f"/open-apis/im/v1/messages/{message.reply_to_message_id}/reply"
            params: dict[str, str] | None = None
        else:
            path = "/open-apis/im/v1/messages"
            params = {"receive_id_type": "chat_id"}

        content_obj = (
            message.card_payload
            if message.msg_type == "interactive" and message.card_payload is not None
            else {"text": message.text}
        )
        body: dict[str, Any] = {
            "msg_type": message.msg_type,
            "content": json.dumps(content_obj, ensure_ascii=False),
        }
        if not message.reply_to_message_id:
            body["receive_id"] = message.chat_id
        elif message.thread_id and message.thread_id != "root":
            body["reply_in_thread"] = True

        return await self._request(
            account=account,
            method="POST",
            path=path,
            params=params,
            json_body=body,
        )

    async def react_emoji(
        self,
        account: AccountSpec,
        message_id: str,
        emoji_type: str,
    ) -> dict[str, Any]:
        path = f"/open-apis/im/v1/messages/{message_id}/reactions"
        return await self._request(
            account=account,
            method="POST",
            path=path,
            json_body={"reaction_type": {"emoji_type": emoji_type}},
        )

    async def _request(
        self,
        account: AccountSpec,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        await self.start()
        assert self._session is not None

        access_token = await self._tokens.get_valid_access_token(account)
        proxy_url = self._proxies.get_proxy_url(account.account_id)
        url = f"{account.region.open_base_url}{path}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=utf-8",
        }

        async with self._session.request(
            method=method,
            url=url,
            params=params,
            json=json_body,
            headers=headers,
            proxy=proxy_url,
        ) as resp:
            payload = await resp.json(content_type=None)
            code = payload.get("code", 0) if isinstance(payload, dict) else None
            if resp.status >= 400 or (code is not None and code != 0):
                msg = (
                    payload.get("msg", str(payload))
                    if isinstance(payload, dict)
                    else str(payload)
                )
                raise LarkRestError(status=resp.status, code=code, message=msg)
            return payload if isinstance(payload, dict) else {"raw": payload}
