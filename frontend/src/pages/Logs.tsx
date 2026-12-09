import { useEffect, useRef, useState, useCallback } from "react";
import { Trash2, Pause, Play, ArrowDownToLine } from "lucide-react";
import { fetchRecentLogs, subscribeToLogs } from "../api/client";
import type { LogEntry, LogLevel } from "../types";
import PageHeader from "../components/PageHeader";

// ── Colour mapping by log level ───────────────────────────────────────────────
const LEVEL_STYLES: Record<LogLevel, string> = {
  DEBUG: "text-muted-foreground",
  INFO:  "text-info",
  WARN:  "text-warning",
  ERROR: "text-destructive",
};

const LEVEL_BADGE: Record<LogLevel, string> = {
  DEBUG: "bg-secondary text-muted-foreground",
  INFO:  "bg-info/40 text-info border border-info/50",
  WARN:  "bg-warning/30 text-warning border border-warning/40",
  ERROR: "bg-destructive/30 text-destructive border border-destructive/40",
};

// ── 日志等级配色（语义 token） ────────────────────────────────────────────────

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
  const [streamState, setStreamState] = useState<string>("连接中…");
  const bottomRef = useRef<HTMLDivElement>(null);
  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  const push = useCallback((entry: LogEntry) => {
    if (pausedRef.current) return;
    setEntries((prev) => {
      if (prev.some((e) => e.id === entry.id)) return prev; // REST 种子 + WS 回放会重叠
      const next = [...prev, entry];
      return next.length > MAX_LOG_ENTRIES ? next.slice(-MAX_LOG_ENTRIES) : next;
    });
  }, []);

  // Initial load from REST（接口返回新→旧，这里翻成旧→新，便于尾部追加 + 自动滚动）
  useEffect(() => {
    fetchRecentLogs(200)
      .then((data) => setEntries([...data].reverse()))
      .catch((err) => setStreamState(err instanceof Error ? err.message : "日志加载失败"));
  }, []);

  // 实时流：断开就明说，绝不伪造日志
  useEffect(() => {
    const cleanup = subscribeToLogs(push, (state) => {
      setStreamState(state === "open" ? "live" : "断线（后端 WS 未连接）");
    });
    return cleanup;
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
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${
                streamState === "live"
                  ? "border-success/40 bg-success/10 text-success"
                  : "border-warning/40 bg-warning/10 text-warning"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  streamState === "live" ? "bg-success animate-pulse" : "bg-warning"
                }`}
              />
              {streamState === "live" ? "实时通道" : streamState}
            </span>
            {/* Level filter */}
            <select
              value={filterLevel}
              onChange={(e) => setFilterLevel(e.target.value as LogLevel | "ALL")}
              className="rounded-lg border border-border bg-secondary px-3 py-1.5 text-sm
                         text-foreground/85 focus:outline-none focus:ring-2 focus:ring-ring"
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
              className="rounded-lg border border-border bg-secondary px-3 py-1.5 text-sm
                         text-foreground placeholder:text-muted-foreground focus:outline-none
                         focus:ring-2 focus:ring-ring w-40"
            />

            {/* Auto-scroll toggle */}
            <button
              onClick={() => setAutoScroll((v) => !v)}
              title={autoScroll ? "关闭自动滚动" : "开启自动滚动"}
              className={`rounded-lg border px-3 py-1.5 text-sm transition-colors
                ${autoScroll
                  ? "border-primary bg-primary/30 text-primary"
                  : "border-border bg-secondary text-muted-foreground"}`}
            >
              <ArrowDownToLine size={14} />
            </button>

            {/* Pause / Resume */}
            <button
              onClick={() => setPaused((v) => !v)}
              className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition-colors
                ${paused
                  ? "border-warning/60 bg-warning/20 text-warning"
                  : "border-border bg-secondary text-muted-foreground hover:bg-muted"}`}
            >
              {paused ? <Play size={13} /> : <Pause size={13} />}
              {paused ? "继续" : "暂停"}
            </button>

            {/* Clear */}
            <button
              onClick={clear}
              className="flex items-center gap-1.5 rounded-lg border border-border
                         bg-secondary px-3 py-1.5 text-sm text-muted-foreground hover:bg-muted"
            >
              <Trash2 size={13} />
              清空
            </button>
          </div>
        }
      />

      {/* ── Log console ── */}
      <div
        className="flex-1 overflow-y-auto rounded-xl border border-border bg-background
                   font-mono text-xs"
        onScroll={(e) => {
          const el = e.currentTarget;
          const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
          setAutoScroll(atBottom);
        }}
      >
        {visible.length === 0 ? (
          <div className="flex h-full items-center justify-center text-muted-foreground/70">
            暂无日志…
          </div>
        ) : (
          <table className="w-full border-collapse">
            <tbody>
              {visible.map((entry) => (
                <tr
                  key={entry.id}
                  className="group border-b border-border hover:bg-card/60"
                >
                  {/* Timestamp */}
                  <td className="whitespace-nowrap px-4 py-1.5 text-muted-foreground/70 select-none w-24">
                    {formatTs(entry.ts)}
                  </td>

                  {/* Level badge */}
                  <td className="px-2 py-1.5 w-16">
                    <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-semibold uppercase ${LEVEL_BADGE[entry.level]}`}>
                      {entry.level}
                    </span>
                  </td>

                  {/* Account ID */}
                  <td className="whitespace-nowrap px-2 py-1.5 text-primary w-32">
                    {entry.account_id ?? <span className="text-muted-foreground/70">—</span>}
                  </td>

                  {/* Chat ID */}
                  <td className="whitespace-nowrap px-2 py-1.5 text-muted-foreground/70 w-28">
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
        <div className="mt-2 text-center text-xs text-warning animate-pulse">
          ⏸ 日志流已暂停，新条目不再写入
        </div>
      )}
    </div>
  );
}
