# Feishu & Lark Anti-Risk Agent Community Matrix

原生 Windows 11 下的**纯 Python、零外部二进制依赖**飞书（国内）& Lark（海外）真实账号防风控 Agent 社群矩阵，附带 React 控制台。

## 目录

```
src/matrix/
├─ api/          FastAPI 控制面（账号 / 代理 / 人设 CRUD、指标、日志流）
├─ adapters/     协议适配：base 抽象 / feishu_lark / lark_rest / lark_ws
├─ agents/       Antigravity worker、/swarm 协同、出站工具、pre_tool_call 拦截
├─ cli/          auth login（User OAuth 首次授权）
├─ core/         按 (account, chat) 拉起 Agent + 异步 LRU
├─ infra/        配置、令牌、Sticky 代理池
├─ policy/       人设、拟人延迟、限流熔断
└─ scheduler/    优先级派发 + 会话锁
frontend/        React 18 + TS + Vite + Tailwind（语义 token + Radix 组件）
config/          accounts.yaml / proxies.yaml / personas/<id>/
profiles/        每账号物理隔离目录（token、会话映射、agent 存档）
data/            SQLite（日计数、消息流水）
```

## 快速开始

```powershell
# 1. 依赖
pip install -e ".[dev]"
cd frontend; pnpm install; cd ..

# 2. 配置
Copy-Item .env.example .env                      # 填 GEMINI_API_KEY
Copy-Item config/accounts.example.yaml config/accounts.yaml
Copy-Item config/proxies.example.yaml  config/proxies.yaml

# 3. 首次授权（每账号一次）
$env:PYTHONPATH="src"
python -m matrix.main auth --account cn_ops_001

# 4. 起控制面（http://127.0.0.1:8000，含 /docs）
python -m matrix.main --serve --port 8000

# 5. 起控制台
cd frontend; pnpm dev --port 5199
```

生产模式下 `frontend/dist` 由 FastAPI 同源托管，只跑一个进程即可。

## 常用命令

| 命令 | 作用 |
|---|---|
| `python -m matrix.main --dry-run` | 校验配置、建隔离目录后退出 |
| `python -m matrix.main` | 跑矩阵守护（WS 长连接 + 调度 + Agent） |
| `python -m matrix.main --serve` | 只跑控制面 API |
| `python -m matrix.main auth --account <id>` | 换 User OAuth token 落盘 |
| `python -m pytest tests -q` | 后端测试 |
| `pnpm build` | 前端构建（tsc + vite） |

## 控制面接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 版本 / uptime / 账号数 |
| GET | `/api/stats` | 看板四项指标 |
| GET POST PATCH DELETE | `/api/accounts`、`/api/accounts/{id}` | 账号 CRUD |
| PATCH | `/api/accounts/{id}/toggle` | 启停（切状态机） |
| GET POST PATCH DELETE | `/api/proxies`、`/api/proxies/{id}` | 代理 CRUD |
| POST | `/api/proxies/{id}/check` | TCP 拨测出口 |
| GET POST PATCH DELETE | `/api/personas`、`/api/personas/{id}` | 人设 CRUD |
| GET | `/api/logs?limit=` | 环形日志 |
| WS | `/ws/logs` | 实时日志流 |

出参一律脱敏：`app_secret` 不下发，`app_id` 打码，不返回 token。

### 多群投放（W1）

```powershell
# 一条命令投 3 个群，群间自动错峰 150 秒
python -m matrix.main cast run --file scripts\2026-12-10.txt `
    --account cn_ops_001 --groups "早盘群,午后群,收盘群" `
    --start 09:15 --interval 45 --stagger 150
```

- 每个群一张独立投放单，互不影响；某群失败不阻塞其他群
- 错峰避免同一秒多群冒同款文案
- `cast status --account X --groups "a,b"` 一次看全部

### 分层与养号（W2）

`config/accounts.yaml` 里每个号多两个字段：

```yaml
tier: core          # core=主力发言 / main=铺量隔天 / longtail=只互动不发言
onboarded_at: ""    # 填日期则进入 7 天养号期
```

| 层 | 每天上限 | 最小间隔 | 节奏 | 允许链接 |
|---|---|---|---|---|
| core | 40 | 20s | 每天 | ✅ |
| main | 15 | 40s | 隔天（偶数日休息） | ❌ |
| longtail | 0 | — | 不主动发言 | ❌ |
| 养号期 | 5 | 90s | 每天 | ❌ |

放行判定在 `cast plan` / `cast run` 都会打印：`分层放行：✓ 可发 — 剩余 40 条`。
要强行绕过加 `--force`（会记日志，别养成习惯）。

### 发送前闸门（W3）

规则在 `config/guardrails.yaml`，改完立即生效：

| 检查 | 级别 | 说明 |
|---|---|---|
| 禁用表述 | blocker | 保证收益 / 稳赚 / 带你回本 等，命中即拦 |
| 链接数量 | blocker | 超过 1 个；非 core 层或养号期一律不许带 |
| 长度 | warning | >800 字或 <4 字 |
| 相似度 | warning | 同批两两 >85% 提示改写 |
| 长文 | blocker | main 层发 >80 字 |

`cast plan` 会先列出来；`cast run` 有 blocker 直接停，确认要发加 `--allow-risky`。

### 数据回流（W4）

```powershell
python -m matrix.main reflux            # 今天
python -m matrix.main reflux --date 2026-12-10
```

```
2026-12-10 数据回流
群                         发出     群消息     发言人    30min接话      命中率
oc_demo_a                 10      12       4         10    100%
合计                        16      15       7         13     81%
```

- `30min接话`：发出后 30 分钟内出现的群消息（按事件去重，不按窗口相加）
- `命中率` = 接话 / 发出，>100% 说明一条话术换来不止一条反应
- 数据来自本地：出站走 `message_log`，入站由长连接写入 `inbound_log`
- HTTP：`GET /api/cast`、`GET /api/reflux`（控制台可直接读）

## 话术投放（cast）—— 当前主力功能


不做内容生成：你写什么就发什么，只负责**按编号顺序、到点发出去**。

### 每天三步

```powershell
$env:PYTHONPATH="src"

# 1) 写话术（一个非空行 = 一条；行首编号只是排序，发送时自动去掉）
notepad scripts\2026-12-10.txt

# 2) 预演：只打印时间轴，不发任何消息
python -m matrix.main cast plan --file scripts\2026-12-10.txt `
    --account cn_ops_001 --chat 早盘交流群 --start 09:15 --interval 45

# 3) 确认无误后真发（Ctrl+C 随时中止，未发的标记 skipped）
python -m matrix.main cast run --file scripts\2026-12-10.txt `
    --account cn_ops_001 --chat 早盘交流群 --start 09:15 --interval 45
```

### 话术单格式

```text
# 「#」开头是注释，不会发
1. 大家早，今天开盘前先看一眼隔夜外盘
2. 昨晚美股收得比较稳，纳指小涨
3、行首编号认「1. 2、3) 4）(5)」这些写法
```

默认剥掉行首编号（编号是给你排序的）；想保留加 `--keep-numbers`。
**「3 个板块」这种正文里的数字不会被误删**——只有「数字+标点」才算编号。

### 常用参数

| 参数 | 含义 |
|---|---|
| `--start 09:15` | 开群后第一条的发送时刻 |
| `--interval 45` | 两条之间的秒数；建议 ≥ 60/每分钟限额 |
| `--jitter 0.2` | 间隔抖动 ±20%，更不像机器（默认 0，完全按表） |
| `--allow-past` | 起始时间已过时立刻开始 |
| `--max-wait 600` | 单条最长等待，超时停止（防止挂一夜） |
| `cast status --account X --chat Y` | 看今天队列：✓ 已发 / ✗ 失败 / … 待发 / 逾期 |

### 群名怎么填

`--chat` 可填 `oc_` 开头的 chat_id，也可填群名。群名需要先缓存：

```powershell
python -m matrix.main chats --account cn_ops_001   # 拉取并缓存到 profiles/<acc>/chats.json
```

### 行为约定（重要）

- **失败不阻塞**：某条发送失败只重试一次，仍失败记 `failed` 并继续发下一条，不卡时间轴。
- **中断不补发**：Ctrl+C 后剩余条目变 `skipped`，不会在你不在的时候突然继续。
- **重启不丢**：队列在 `data/matrix.db`，`cast status` 随时可查。
- **仍然过闸**：每条都要过 `MessageGateway` 的去重与配额，不会因为"是我手写的"就绕过限流。

## 前端约定


- **不静默降级**：任何接口失败都抛 `ApiError`，页面显示原因并弹 toast，绝不用假数据冒充。
- **语义 token**：颜色只允许 `bg-card` / `text-muted-foreground` / `border-border` 这类语义类，禁止 `slate-800` 原始刻度。
- **亮暗双主题**：`<html class="dark">` + CSS 变量，`localStorage` 持久化。
- **组件来自 Radix**：Dialog / AlertDialog / Switch / Select / Sonner，自带焦点陷阱与无障碍。

## 协议与出站约束（Phase D）

飞书长连接**不是 JSON**：传输层是 protobuf `Frame`，客户端必须把同一帧回写
`Response{code:200, headers[message_id]}` 才算 ack，否则服务端会持续重投事件。
因此本项目不再自写 WS 客户端，改用官方 `lark-oapi`（`adapters/lark_ws_sdk.py`），
它负责 Frame 编解码、PING/PONG、合包（sum/seq）、重连与 ack。

三条硬约束：

1. **唯一出站口**：所有发送必须经 `core/gateway.MessageGateway.send()`。
   它按顺序做「内容去重 → 配额扣减 → 拟人延迟 → 发送 → 计数落库」。
   历史 bug：SDK hook 与 adapter 各扣一次配额，`per_minute_max=3` 实际只能发 1~2 条。
2. **入站去重**：按 `event_id` 走 2000 条 LRU，重投事件直接丢弃。
3. **配额不随重启清零**：日计数与消息流水落 `data/matrix.db`（SQLite）。

## 密钥

`profiles/account_<id>/` 下的 token 在 Windows 上用 **DPAPI**（`CryptProtectData`，
机器+用户绑定）加密为 `oauth_token.json.enc`；读到旧明文会自动迁移成密文。
换机器或换用户后密文解不开，需重新 `auth login`。


## 说明

- 令牌以明文 JSON 存在 `profiles/account_<id>/oauth_token.json`，`profiles/` 已在 `.gitignore` 中；上生产前建议加 DPAPI 加密。
- `--dry-run` 与 `--serve` 不需要 `google-antigravity`；真跑 Agent 才需要 `pip install google-antigravity` 与 `GEMINI_API_KEY`。
