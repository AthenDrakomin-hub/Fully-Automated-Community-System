"""列出账号所在群，缓存「群名 → chat_id」到 profiles/<acc>/chats.json。

话术投放只需要 chat_id；你平时用群名思考，所以先把映射存下来。
需要该账号已有有效 User OAuth token（跑过 `matrix auth`）。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from matrix.adapters.lark_rest import FeishuLarkRestClient, LarkRestError
from matrix.api.logbus import LogBus
from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import StickyProxyPool
from matrix.infra.token_manager import TokenManager, TokenError

logger = logging.getLogger(__name__)

CHATS_PATH = "/open-apis/im/v1/chats"


async def fetch_chat_page(client: FeishuLarkRestClient, account, page_token: str | None):
    """直接用底层 _request，绕开 send_message 的语义。"""
    params = {"page_size": "100", "user_id_type": "open_id"}
    if page_token:
        params["page_token"] = page_token
    return await client._request(  # noqa: SLF001 - 内部 REST 复用
        account=account, method="GET", path=CHATS_PATH, params=params
    )


async def list_chats(workspace: Path, account_id: str) -> None:
    config = ConfigManager(workspace_root=workspace)
    accounts = {a.account_id: a for a in config.load_accounts()}
    account = accounts.get(account_id)
    if account is None:
        raise SystemExit(f"config/accounts.yaml 里没有账号「{account_id}」")

    proxies = StickyProxyPool(proxies=config.load_proxies())
    proxies.bind_account(account)
    token_mgr = TokenManager(config_manager=config, proxy_pool=proxies)
    client = FeishuLarkRestClient(token_manager=token_mgr, proxy_pool=proxies)

    mapping: dict[str, str] = {}
    page_token: str | None = None
    try:
        while True:
            payload = await fetch_chat_page(client, account, page_token)
            data = payload.get("data") or {}
            for item in data.get("items") or []:
                name = str(item.get("name") or item.get("chat_id"))
                mapping[name] = str(item.get("chat_id"))
            page_token = data.get("page_token") or None
            if not (data.get("has_more") and page_token):
                break
    except TokenError as exc:
        raise SystemExit(f"该账号还没有有效 token，先跑 matrix auth：{exc}") from exc
    except LarkRestError as exc:
        raise SystemExit(f"拉取群列表失败（{exc.status}）：{exc.message}") from exc
    finally:
        await client.close()

    paths = config.get_profile_paths(account_id)
    out = paths.root_dir / "chats.json"
    out.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"账号 {account_id} 共 {len(mapping)} 个群，已缓存到 {out}")
    for name, cid in sorted(mapping.items()):
        print(f"  {cid}  {name}")
