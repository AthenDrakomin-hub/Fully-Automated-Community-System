import { useEffect, useState, useCallback } from "react";
import {
  Users, MessageSquare, ShieldOff, Activity, RefreshCw,
} from "lucide-react";
import { fetchStats } from "../api/client";
import type { DashboardStats } from "../types";
import PageHeader from "../components/PageHeader";
import StatCard from "../components/StatCard";
import Spinner from "../components/Spinner";

// ── Minimal SVG ring chart ───────────────────────────────────────────────────
function OnlineRing({ online, total }: { online: number; total: number }) {
  const pct = total === 0 ? 0 : online / total;
  const r = 36;
  const circ = 2 * Math.PI * r;
  const dash = pct * circ;

  return (
    <div className="flex flex-col items-center justify-center gap-2">
      <svg width="96" height="96" viewBox="0 0 96 96">
        <circle cx="48" cy="48" r={r} fill="none" stroke="#1e293b" strokeWidth="10" />
        <circle
          cx="48" cy="48" r={r} fill="none"
          stroke="#6366f1"
          strokeWidth="10"
          strokeDasharray={`${dash} ${circ}`}
          strokeLinecap="round"
          transform="rotate(-90 48 48)"
          style={{ transition: "stroke-dasharray 0.6s ease" }}
        />
        <text
          x="48" y="48"
          textAnchor="middle" dominantBaseline="central"
          className="fill-slate-100 text-lg font-semibold"
          style={{ fontSize: 15, fontFamily: "inherit" }}
        >
          {Math.round(pct * 100)}%
        </text>
      </svg>
      <p className="text-xs text-slate-500">在线率</p>
    </div>
  );
}

// ── Mock data while backend is not running ───────────────────────────────────
const MOCK: DashboardStats = {
  online_accounts: 48,
  total_accounts: 72,
  messages_sent_today: 1_204,
  blocked_today: 37,
  active_sessions: 93,
};

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date());

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStats();
      setStats(data);
    } catch {
      // Fall back to mock data so the UI is always demonstrable
      setStats(MOCK);
      setError("无法连接后端，显示模拟数据");
    } finally {
      setLoading(false);
      setLastRefresh(new Date());
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 30_000);
    return () => clearInterval(id);
  }, [load]);

  const s = stats ?? MOCK;

  return (
    <div className="px-8 pb-8">
      <PageHeader
        title="数据总览"
        subtitle={`最后更新 ${lastRefresh.toLocaleTimeString("zh-CN")}`}
        actions={
          <button
            onClick={load}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800
                       px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-700 disabled:opacity-50
                       transition-colors"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      {error && (
        <div className="mb-5 flex items-center gap-2 rounded-lg border border-amber-800/50
                        bg-amber-900/20 px-4 py-3 text-sm text-amber-400">
          <ShieldOff size={15} />
          {error}
        </div>
      )}

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Spinner message="加载统计数据…" />
        </div>
      ) : (
        <>
          {/* ── KPI cards ── */}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard
              label="在线账号"
              value={`${s.online_accounts} / ${s.total_accounts}`}
              icon={Users}
              iconColor="text-indigo-400"
              delta={`共 ${s.total_accounts} 个账号`}
            />
            <StatCard
              label="今日发送消息"
              value={s.messages_sent_today}
              icon={MessageSquare}
              iconColor="text-emerald-400"
              delta="+今日累计"
              deltaColor="text-emerald-400"
            />
            <StatCard
              label="防封拦截次数"
              value={s.blocked_today}
              icon={ShieldOff}
              iconColor="text-amber-400"
              delta="限流 + 熔断"
              deltaColor="text-amber-400"
            />
            <StatCard
              label="活跃会话"
              value={s.active_sessions}
              icon={Activity}
              iconColor="text-sky-400"
              delta="当前 LRU 缓存中"
              deltaColor="text-sky-400"
            />
          </div>

          {/* ── Secondary panel ── */}
          <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
            {/* Ring chart */}
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-6 flex flex-col items-center justify-center">
              <OnlineRing online={s.online_accounts} total={s.total_accounts} />
              <div className="mt-4 flex gap-6 text-sm">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <span className="inline-block h-2 w-2 rounded-full bg-indigo-500" />
                  在线 {s.online_accounts}
                </span>
                <span className="flex items-center gap-1.5 text-slate-400">
                  <span className="inline-block h-2 w-2 rounded-full bg-slate-600" />
                  离线 {s.total_accounts - s.online_accounts}
                </span>
              </div>
            </div>

            {/* Quick metrics table */}
            <div className="col-span-2 rounded-xl border border-slate-800 bg-slate-900 p-6">
              <h2 className="mb-4 text-sm font-medium text-slate-400">运行指标</h2>
              <table className="w-full text-sm">
                <tbody className="divide-y divide-slate-800">
                  {[
                    { label: "平均每账号今日消息数", value: s.total_accounts ? Math.round(s.messages_sent_today / s.total_accounts) : 0 },
                    { label: "拦截率（拦截 / 总请求）", value: s.messages_sent_today + s.blocked_today === 0 ? "0%" : `${((s.blocked_today / (s.messages_sent_today + s.blocked_today)) * 100).toFixed(1)}%` },
                    { label: "LRU 活跃会话 / 在线账号", value: s.online_accounts ? (s.active_sessions / s.online_accounts).toFixed(2) : "0" },
                    { label: "离线账号数", value: s.total_accounts - s.online_accounts },
                  ].map(({ label, value }) => (
                    <tr key={label}>
                      <td className="py-2.5 text-slate-400">{label}</td>
                      <td className="py-2.5 text-right font-mono text-slate-100 tabular-nums">
                        {value}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
