import { useEffect, useRef, useState, useCallback } from "react";
import { Trash2, Pause, Play, ArrowDownToLine } from "lucide-react";
import { fetchRecentLogs, subscribeToLogs } from "../api/client";
import type { LogEntry, LogLevel } from "../types";
import PageHeader from "../components/PageHeader";

// ── Colour mapping by log level ───────────────────────────────────────────────
const LEVEL_STYLES: Record<LogLevel, string> = {
  DEBUG: "text-slate-500",
  INFO:  "text-sky-400",
  WARN:  "text-amber-400",
  ERROR: "text-red-400",
};

const LEVEL_BADGE: Record<LogLevel, string> = {
  DEBUG: "bg-slate-800 text-slate-500",
  INFO:  "bg-sky-900/40 text-sky-400 border border-sky-800/50",
  WARN:  "bg-amber-900/30 text-amber-400 border border-amber-700/40",
  ERROR: "bg-red-900/30 text-red-400 border border-red-700/40",
};

// ── Generate mock log stream for offline demo ─────────────────────────────────
const MOCK_TEMPLATES = [
  (n: number) => ({ level: "INFO",  account_id: `acc_${String(n % 60 + 1).padStart(3,"0")}`, chat_id: `oc_${n}`, message: `在群聊 oc_${n} 中发送了消息 "${["收到了解", "好的", "稍后跟进"][n % 3]}"` }),
  (n: number) => ({ level: "WARN",  account_id: `acc_${String(n % 60 + 1).padStart(3,"0")}`, chat_id: `oc_${n}`, message: `限流冷却中，跳过本次发送 (chat_cooldown)` }),
  (n: number) => ({ level: "INFO",  account_id: `acc_${String(n % 60 + 1).padStart(3,"0")}`, chat_id: null,       message: `OAuth Token 刷新成功` }),
  (n: number) => ({ level: "ERROR", account_id: `acc_${String(n % 60 + 1).padStart(3,"0")}`, chat_id: `oc_${n}`, message: `REST 请求失败 status=429, 熔断器触发 (open for 600s)` }),
  (n: number) => ({ level: "DEBUG", account_id: null,                                          chat_id: null,       message: `LRU 驱逐空闲会话 acc_0${n % 9 + 1}:oc_${n} (空闲 918s)` }),
  (n: number) => ({ level: "INFO",  account_id: `acc_${String(n % 60 + 1).padStart(3,"0")}`, chat_id: `oc_${n}`, message: `WS 重连成功 (尝试 ${n % 3 + 1} 次)` }),
] as const;

function genMockEntry(n: number): LogEntry {
  const tpl = MOCK_TEMPLATES[n % MOCK_TEMPLATES.length](n);
  return {
    id: `mock-${n}-${Date.now()}`,
    ts: new Date().toISOString(),
    level: tpl.level as LogLevel,
    account_id: tpl.account_id,
    chat_id: tpl.chat_id,
    message: tpl.message,
  };
}

const MAX_LOG_ENTRIES = 1_000;
const LEVELS: LogLevel[] = ["DEBUG", "INFO", "WARN", "ERROR"];

function formatTs(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString("zh-CN", { hour12: false });
  } catch {
    return iso;
  }
}

export default function Logs() {
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [paused, setPaused] = useState(false);
  const [filterLevel, setFilterLevel] = useState<LogLevel | "ALL">("ALL");
  const [filterAccount, setFilterAccount] = useState("");
  const [autoScroll, setAutoScroll] = useState(true);
  const bottomRef = useRef<HTMLDivElement>(null);
  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  const push = useCallback((entry: LogEntry) => {
    if (pausedRef.current) return;
    setEntries((prev) => {
      const next = [...prev, entry];
      return next.length > MAX_LOG_ENTRIES ? next.slice(-MAX_LOG_ENTRIES) : next;
    });
  }, []);

  // Initial load from REST
  useEffect(() => {
    fetchRecentLogs(200)
      .then((data) => setEntries(data))
      .catch(() => {
        // Backend offline → seed with 40 mock entries
        const seed = Array.from({ length: 40 }, (_, i) => genMockEntry(i));
        setEntries(seed);
      });
  }, []);

  // WebSocket stream, fall back to mock interval
  useEffect(() => {
    let counter = 50;
    let cleanup: (() => void) | null = null;
    let interval: ReturnType<typeof setInterval> | null = null;

    try {
      cleanup = subscribeToLogs(push, () => {
        // WS error → start mock interval
        cleanup?.();
        interval = setInterval(() => {
          push(genMockEntry(counter++));
        }, 1_800);
      });
    } catch {
      interval = setInterval(() => {
        push(genMockEntry(counter++));
      }, 1_800);
    }

    return () => {
      cleanup?.();
      if (interval) clearInterval(interval);
    };
  }, [push]);

  // Auto-scroll
  useEffect(() => {
    if (autoScroll && !paused) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [entries, autoScroll, paused]);

  const clear = () => setEntries([]);

  const visible = entries.filter((e) => {
    if (filterLevel !== "ALL" && e.level !== filterLevel) return false;
    if (filterAccount && !e.account_id?.includes(filterAccount)) return false;
    return true;
  });

  return (
    <div className="flex flex-col h-full px-8 pb-8">
      <PageHeader
        title="实时运行日志"
        subtitle={`显示 ${visible.length} 条 / 共 ${entries.length} 条`}
        actions={
          <div className="flex items-center gap-2">
            {/* Level filter */}
            <select
              value={filterLevel}
              onChange={(e) => setFilterLevel(e.target.value as LogLevel | "ALL")}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm
                         text-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="ALL">全部级别</option>
              {LEVELS.map((l) => (
                <option key={l} value={l}>{l}</option>
              ))}
            </select>

            {/* Account filter */}
            <input
              type="text"
              placeholder="账号 ID 筛选…"
              value={filterAccount}
              onChange={(e) => setFilterAccount(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm
                         text-slate-200 placeholder-slate-500 focus:outline-none
                         focus:ring-2 focus:ring-indigo-500 w-40"
            />

            {/* Auto-scroll toggle */}
            <button
              onClick={() => setAutoScroll((v) => !v)}
              title={autoScroll ? "关闭自动滚动" : "开启自动滚动"}
              className={`rounded-lg border px-3 py-1.5 text-sm transition-colors
                ${autoScroll
                  ? "border-indigo-700 bg-indigo-900/30 text-indigo-400"
                  : "border-slate-700 bg-slate-800 text-slate-400"}`}
            >
              <ArrowDownToLine size={14} />
            </button>

            {/* Pause / Resume */}
            <button
              onClick={() => setPaused((v) => !v)}
              className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition-colors
                ${paused
                  ? "border-amber-700/60 bg-amber-900/20 text-amber-400"
                  : "border-slate-700 bg-slate-800 text-slate-400 hover:bg-slate-700"}`}
            >
              {paused ? <Play size={13} /> : <Pause size={13} />}
              {paused ? "继续" : "暂停"}
            </button>

            {/* Clear */}
            <button
              onClick={clear}
              className="flex items-center gap-1.5 rounded-lg border border-slate-700
                         bg-slate-800 px-3 py-1.5 text-sm text-slate-400 hover:bg-slate-700"
            >
              <Trash2 size={13} />
              清空
            </button>
          </div>
        }
      />

      {/* ── Log console ── */}
      <div
        className="flex-1 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950
                   font-mono text-xs"
        onScroll={(e) => {
          const el = e.currentTarget;
          const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
          setAutoScroll(atBottom);
        }}
      >
        {visible.length === 0 ? (
          <div className="flex h-full items-center justify-center text-slate-600">
            暂无日志…
          </div>
        ) : (
          <table className="w-full border-collapse">
            <tbody>
              {visible.map((entry) => (
                <tr
                  key={entry.id}
                  className="group border-b border-slate-900 hover:bg-slate-900/60"
                >
                  {/* Timestamp */}
                  <td className="whitespace-nowrap px-4 py-1.5 text-slate-600 select-none w-24">
                    {formatTs(entry.ts)}
                  </td>

                  {/* Level badge */}
                  <td className="px-2 py-1.5 w-16">
                    <span className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${LEVEL_BADGE[entry.level]}`}>
                      {entry.level}
                    </span>
                  </td>

                  {/* Account ID */}
                  <td className="whitespace-nowrap px-2 py-1.5 text-indigo-400 w-32">
                    {entry.account_id ?? <span className="text-slate-700">—</span>}
                  </td>

                  {/* Chat ID */}
                  <td className="whitespace-nowrap px-2 py-1.5 text-slate-600 w-28">
                    {entry.chat_id ?? "—"}
                  </td>

                  {/* Message */}
                  <td className={`px-3 py-1.5 ${LEVEL_STYLES[entry.level]}`}>
                    {entry.message}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div ref={bottomRef} />
      </div>

      {paused && (
        <div className="mt-2 text-center text-xs text-amber-500 animate-pulse">
          ⏸ 日志流已暂停，新条目不再写入
        </div>
      )}
    </div>
  );
}
