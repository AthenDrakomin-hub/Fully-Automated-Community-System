# Feishu & Lark Anti-Risk Agent Community Matrix

原生 Windows 11 下的**纯 Python、零外部二进制依赖**飞书（国内）& Lark（海外）真实账号防风控 Agent 社群矩阵骨架。

## 核心架构特性

- **纯 Python 零外部 CLI 依赖**：基于 `asyncio`、`aiohttp`（REST）和 `websockets`（长连接），不依赖 `lark-cli`、`agy` CLI、`botmux`、`tmux` 或 Playwright。
- **物理级身份隔离 (`infra/` + `profiles/account_{id}/`)**：复刻 `LARKSUITE_CLI_CONFIG_DIR` 隔离思想，通过 `ConfigManager` 与 `TokenManager` 为每个账号建立独立目录，闭环管理 User OAuth Token、会话 `conversation_id` 映射及 Antigravity `save_dir` / `app_data_dir`。
- **Sticky Session 代理池 (`infra/proxy_pool.py`)**：`1 账号 : 1 固定出口 IP`，禁止随机轮换。
- **按会话按需拉起 + 异步 LRU 缓存 (`core/orchestrator.py`)**：基于 `(account_id, chat_id)` 动态加载与缓存 `Agent` 实例，空闲超时（默认 15 分钟）自动销毁释放内存，同时跨群共享同一个 `account_id` 的 `Persona`。
- **防风控与并发调度 (`policy/`, `scheduler/`, `adapters/`)**：`asyncio.PriorityQueue` + `asyncio.Semaphore` + `(account_id, chat_id, thread_id)` `asyncio.Lock`；`BaseAdapter` 抽象与 `HumanizeStrategy` 延迟接口；`RateLimiter` + 连续报错熔断器。
- **Google Antigravity SDK 集成 (`agents/`)**：使用 `GEMINI_API_KEY` 鉴权，`@hooks.pre_tool_call_decide` 出站拦截，支持 `SubagentConfig` / `/swarm` 矩阵协同。

## 快速开始 (Windows 11)

1. 复制 `.env.example` 为 `.env`，填入 `GEMINI_API_KEY`。
2. 复制 `config/accounts.example.yaml` 与 `config/proxies.example.yaml` 并填入真实账号与 Sticky 代理配置。
3. 安装 Google Antigravity SDK 与开发测试依赖（可选）：
   ```powershell
   pip install -e ".[dev]"
   ```
4. 运行自动化测试：
   ```powershell
   python -m unittest discover -s tests -v
   ```
5. Dry-Run 自检：
   ```powershell
   $env:PYTHONPATH="src"; python -m matrix.main --dry-run
   ```
