"""首次授权：换取 User OAuth token 并写入 profiles/account_<id>/oauth_token.json。"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import webbrowser
from urllib.parse import urlencode

import aiohttp

from matrix.infra.config_manager import ConfigManager
from matrix.infra.token_manager import TokenManager
from matrix.models import AccountSpec, OAuthTokenRecord, Region

logger = logging.getLogger(__name__)

AUTHORIZE_PATH = "/open-apis/authen/v1/authorize"
TOKEN_PATH = "/open-apis/authen/v2/oauth/token"
DEFAULT_SCOPES = "im:message im:message:send_as_bot offline_access contact:user.base:readonly"


def build_authorize_url(
    account: AccountSpec,
    redirect_uri: str,
    state: str,
    scopes: str = DEFAULT_SCOPES,
) -> str:
    query = urlencode(
        {
            "app_id": account.app_id,
            "redirect_uri": redirect_uri,
            "scope": scopes,
            "state": state,
        }
    )
    return f"{account.region.open_base_url}{AUTHORIZE_PATH}?{query}"


async def exchange_code(
    session: aiohttp.ClientSession,
    account: AccountSpec,
    code: str,
    redirect_uri: str,
) -> OAuthTokenRecord:
    url = f"{account.region.open_base_url}{TOKEN_PATH}"
    body = {
        "grant_type": "authorization_code",
        "client_id": account.app_id,
        "client_secret": account.app_secret,
        "code": code,
        "redirect_uri": redirect_uri,
    }
    async with session.post(url, json=body) as resp:
        data = await resp.json(content_type=None)
        if resp.status >= 400 or data.get("code", 0) != 0:
            raise RuntimeError(f"换取 token 失败：status={resp.status} payload={data}")
        now = time.time()
        return OAuthTokenRecord(
            access_token=str(data["access_token"]),
            refresh_token=str(data.get("refresh_token", "")),
            expires_at_epoch=now + float(data.get("expires_in", 7200)),
            refresh_expires_at_epoch=now + float(data.get("refresh_token_expires_in", 2592000)),
            token_type=str(data.get("token_type", "Bearer")),
            scope=str(data.get("scope", "")),
        )


async def login(
    account: AccountSpec,
    config_manager: ConfigManager,
    port: int = 8787,
    open_browser: bool = True,
    timeout_sec: int = 300,
) -> OAuthTokenRecord:
    """起本地回调服务 → 打开授权页 → 收到 code → 落盘 token。"""
    state = secrets.token_urlsafe(16)
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    result: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    from aiohttp import web

    async def handle(request: web.Request) -> web.Response:
        if request.query.get("state") != state:
            return web.Response(text="state 不匹配，拒绝。", status=400)
        code = request.query.get("code")
        if not code:
            return web.Response(text="回调缺少 code。", status=400)
        if not result.done():
            result.set_result(code)
        return web.Response(
            text="授权完成，可以关闭此页面回到终端。", content_type="text/plain"
        )

    app = web.Application()
    app.router.add_get("/callback", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()

    url = build_authorize_url(account, redirect_uri, state)
    logger.info("请在浏览器中打开授权链接：%s", url)
    if open_browser:
        webbrowser.open(url)

    try:
        code = await asyncio.wait_for(result, timeout=timeout_sec)
        async with aiohttp.ClientSession() as session:
            token = await exchange_code(session, account, code, redirect_uri)
        TokenManager(config_manager).save_token(account.account_id, token)
        logger.info(
            "已写入 %s",
            config_manager.get_profile_paths(account.account_id).oauth_token_file,
        )
        return token
    finally:
        await runner.cleanup()


def load_account(config_manager: ConfigManager, account_id: str) -> AccountSpec:
    for acc in config_manager.load_accounts():
        if acc.account_id == account_id:
            return acc
    raise SystemExit(f"未找到账号「{account_id}」，请先检查 config/accounts.yaml")
