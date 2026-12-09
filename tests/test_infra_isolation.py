"""Tests for profiles/account_{id}/ physical isolation, TokenManager, and StickyProxyPool."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path

from matrix.infra.config_manager import ConfigManager
from matrix.infra.proxy_pool import ProxyBindingError, StickyProxyPool
from matrix.infra.token_manager import TokenManager
from matrix.models import AccountSpec, OAuthTokenRecord, ProxySpec, Region


class InfraIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile_dirs_and_concurrent_token_refresh_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = ConfigManager(workspace_root=root)

            acc_cn = AccountSpec(
                account_id="cn_01",
                region=Region.FEISHU,
                app_id="app_cn",
                app_secret="sec_cn",
                user_open_id="ou_cn",
            )
            acc_us = AccountSpec(
                account_id="us_01",
                region=Region.LARK,
                app_id="app_us",
                app_secret="sec_us",
                user_open_id="ou_us",
            )

            refresh_calls = {"cn_01": 0, "us_01": 0}

            async def fake_refresh(acc: AccountSpec, current: OAuthTokenRecord) -> OAuthTokenRecord:
                refresh_calls[acc.account_id] += 1
                await asyncio.sleep(0.02)
                return OAuthTokenRecord(
                    access_token=f"fresh_{acc.account_id}",
                    refresh_token=f"rt_fresh_{acc.account_id}",
                    expires_at_epoch=time.time() + 3600,
                )

            mgr = TokenManager(config_manager=cfg, refresh_handler=fake_refresh)
            expired = OAuthTokenRecord(
                access_token="old",
                refresh_token="rt_old",
                expires_at_epoch=time.time() - 10,
            )
            mgr.save_token("cn_01", expired)
            mgr.save_token("us_01", expired)

            # Fire concurrent token fetches for both accounts
            results = await asyncio.gather(
                *[mgr.get_valid_access_token(acc_cn) for _ in range(5)],
                *[mgr.get_valid_access_token(acc_us) for _ in range(5)],
            )
            self.assertEqual(results[:5], ["fresh_cn_01"] * 5)
            self.assertEqual(results[5:], ["fresh_us_01"] * 5)
            self.assertEqual(refresh_calls["cn_01"], 1)
            self.assertEqual(refresh_calls["us_01"], 1)

            p_cn = cfg.get_profile_paths("cn_01")
            p_us = cfg.get_profile_paths("us_01")
            self.assertNotEqual(p_cn.root_dir, p_us.root_dir)

            def _token_file_exists(p) -> bool:
                # Windows 上落 DPAPI 密文，其余平台落明文
                return p.oauth_token_file.exists() or p.oauth_token_file.with_suffix(
                    ".json.enc"
                ).exists()

            self.assertTrue(_token_file_exists(p_cn))
            self.assertTrue(_token_file_exists(p_us))

    def test_sticky_proxy_enforces_one_to_one_and_region_match(self) -> None:
        proxy_cn = ProxySpec(
            proxy_id="p_cn",
            scheme="http",
            host="127.0.0.1",
            port=8001,
            sticky_session_id="sess_cn",
            region=Region.FEISHU,
        )
        proxy_cn_2 = ProxySpec(
            proxy_id="p_cn_2",
            scheme="http",
            host="127.0.0.1",
            port=8002,
            sticky_session_id="sess_cn_2",
            region=Region.FEISHU,
        )
        pool = StickyProxyPool(proxies=[proxy_cn, proxy_cn_2])

        acc1 = AccountSpec("a1", Region.FEISHU, "app", "sec", "ou_1", proxy_id="p_cn")
        acc2_shared = AccountSpec("a2", Region.FEISHU, "app", "sec", "ou_2", proxy_id="p_cn")
        acc_mismatch = AccountSpec("a3", Region.LARK, "app", "sec", "ou_3", proxy_id="p_cn_2")

        self.assertEqual(pool.bind_account(acc1), proxy_cn)
        with self.assertRaises(ProxyBindingError):
            pool.bind_account(acc2_shared)
        with self.assertRaises(ProxyBindingError):
            pool.bind_account(acc_mismatch)

        # Attempting to rotate acc1 to another proxy fails
        acc1_rotated = AccountSpec("a1", Region.FEISHU, "app", "sec", "ou_1", proxy_id="p_cn_2")
        with self.assertRaises(ProxyBindingError):
            pool.bind_account(acc1_rotated)


if __name__ == "__main__":
    unittest.main()
