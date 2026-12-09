"""控制面 API 测试：账号 / 代理 / 人设 CRUD 与冲突语义。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from matrix.api.app import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "accounts.yaml").write_text(
        "accounts: []\n", encoding="utf-8"
    )
    (tmp_path / "config" / "proxies.yaml").write_text("proxies: []\n", encoding="utf-8")
    app = create_app(workspace_root=tmp_path)
    with TestClient(app) as c:
        yield c


def test_health_and_stats(client: TestClient) -> None:
    assert client.get("/api/health").json()["ok"] is True
    stats = client.get("/api/stats").json()
    assert set(stats) == {
        "online_accounts",
        "total_accounts",
        "messages_sent_today",
        "blocked_today",
        "active_sessions",
    }


def test_account_crud_flow(client: TestClient) -> None:
    created = client.post(
        "/api/accounts",
        json={"account_id": "cn_ops_999", "region": "feishu", "persona_id": "default_member"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["account_id"] == "cn_ops_999"
    assert body["status"] == "offline"
    assert body["has_token"] is False

    # 重复建号 → 409
    dup = client.post("/api/accounts", json={"account_id": "cn_ops_999"})
    assert dup.status_code == 409

    # 列表命中
    rows = client.get("/api/accounts").json()
    assert [r["account_id"] for r in rows] == ["cn_ops_999"]

    # 启停
    toggled = client.patch("/api/accounts/cn_ops_999/toggle", json={"enabled": True})
    assert toggled.status_code == 200
    assert toggled.json()["status"] == "online"
    assert toggled.json()["enabled"] is True

    # 部分更新
    patched = client.patch(
        "/api/accounts/cn_ops_999", json={"persona_id": "default_member", "locale": "en-US"}
    )
    assert patched.status_code == 200

    # 删除
    assert client.delete("/api/accounts/cn_ops_999").json()["deleted"] == "cn_ops_999"
    assert client.get("/api/accounts").json() == []
    assert client.delete("/api/accounts/cn_ops_999").status_code == 404


def test_account_id_validation(client: TestClient) -> None:
    bad = client.post("/api/accounts", json={"account_id": "有中文 空格"})
    assert bad.status_code == 422


def test_proxy_binding_blocks_delete(client: TestClient) -> None:
    client.post(
        "/api/proxies",
        json={
            "proxy_id": "p1",
            "scheme": "http",
            "host": "127.0.0.1",
            "port": 7890,
            "region": "feishu",
            "sticky_session_id": "s1",
        },
    )
    client.post("/api/accounts", json={"account_id": "acc1", "proxy_id": "p1"})

    listed = client.get("/api/proxies").json()[0]
    assert listed["bound_accounts"] == ["acc1"]

    blocked = client.delete("/api/proxies/p1")
    assert blocked.status_code == 409
    assert "仍被" in blocked.json()["detail"]

    client.delete("/api/accounts/acc1")
    assert client.delete("/api/proxies/p1").status_code == 200


def test_persona_in_use_blocks_delete(client: TestClient) -> None:
    made = client.post(
        "/api/personas",
        json={
            "persona_id": "moderator",
            "display_name": "社群主持",
            "agents_md": "你是社群主持，语气克制。",
            "reply_probability": 0.7,
        },
    )
    assert made.status_code == 201, made.text
    assert made.json()["rate_limit"]["per_minute_max"] == 3

    client.post("/api/accounts", json={"account_id": "acc_x", "persona_id": "moderator"})
    assert client.delete("/api/personas/moderator").status_code == 409

    client.delete("/api/accounts/acc_x")
    assert client.delete("/api/personas/moderator").status_code == 200


def test_logs_endpoint(client: TestClient) -> None:
    rows = client.get("/api/logs?limit=10").json()
    assert isinstance(rows, list)
    for row in rows:
        assert {"id", "ts", "level", "message"} <= set(row)


def test_accounts_persisted_to_yaml(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/accounts", json={"account_id": "persisted_one"})
    text = (tmp_path / "config" / "accounts.yaml").read_text(encoding="utf-8")
    assert "persisted_one" in text
