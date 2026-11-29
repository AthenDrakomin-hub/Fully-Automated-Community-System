import { useEffect, useState, useCallback } from "react";
import { RefreshCw, Search, Globe2, Wifi, WifiOff } from "lucide-react";
import { fetchAccounts, updateAccountPersona, toggleAccount } from "../api/client";
import type { Account } from "../types";
import PageHeader from "../components/PageHeader";
import StatusBadge from "../components/StatusBadge";
import PersonaSelect from "../components/PersonaSelect";
import Spinner from "../components/Spinner";

// ── Mock data for offline demo ────────────────────────────────────────────────
const PERSONAS = [
  { value: "default_member",  label: "默认社群成员" },
  { value: "tech_lead_cn",    label: "技术负责人 (CN)" },
  { value: "global_mod",      label: "全球社群管理员" },
  { value: "silent_lurker",   label: "潜水观察者" },
];

function makeMock(n: number): Account[] {
  const statuses: Account["status"][] = ["online", "online", "online", "offline", "circuit_open", "rate_limited"];
  const regions: Account["region"][] = ["feishu", "feishu", "lark"];
  return Array.from({ length: n }, (_, i) => ({
    account_id: `acc_${String(i + 1).padStart(3, "0")}`,
    region: regions[i % regions.length],
    user_open_id: `ou_${Math.random().toString(36).slice(2, 10)}`,
    proxy_id: `proxy_${(i % 20) + 1}`,
    proxy_ip: `${10 + (i % 8)}.${(i * 7) % 256}.${(i * 13) % 256}.${(i * 3 + 1) % 256}`,
    persona_id: PERSONAS[i % PERSONAS.length].value,
    status: statuses[i % statuses.length],
    enabled: i % 11 !== 0,
    active_sessions: Math.floor(Math.random() * 6),
  }));
}

const MOCK_ACCOUNTS = makeMock(60);

export default function Accounts() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchAccounts();
      setAccounts(data);
      setError(null);
    } catch {
      setAccounts(MOCK_ACCOUNTS);
      setError("无法连接后端，显示模拟数据");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handlePersonaChange = async (account_id: string, persona_id: string) => {
    setSavingId(account_id);
    try {
      const updated = await updateAccountPersona(account_id, persona_id);
      setAccounts((prev) => prev.map((a) => a.account_id === account_id ? updated : a));
    } catch {
      // Optimistic local update for demo
      setAccounts((prev) =>
        prev.map((a) => a.account_id === account_id ? { ...a, persona_id } : a)
      );
    } finally {
      setSavingId(null);
    }
  };

  const handleToggle = async (account_id: string, enabled: boolean) => {
    setSavingId(account_id);
    try {
      const updated = await toggleAccount(account_id, enabled);
      setAccounts((prev) => prev.map((a) => a.account_id === account_id ? updated : a));
    } catch {
      setAccounts((prev) =>
        prev.map((a) => a.account_id === account_id ? { ...a, enabled } : a)
      );
    } finally {
      setSavingId(null);
    }
  };

  const filtered = accounts.filter(
    (a) =>
      a.account_id.toLowerCase().includes(search.toLowerCase()) ||
      (a.proxy_ip ?? "").includes(search) ||
      a.user_open_id.toLowerCase().includes(search.toLowerCase())
  );

  const onlineCount = accounts.filter((a) => a.status === "online").length;

  return (
    <div className="flex flex-col h-full px-8 pb-8">
      <PageHeader
        title="账号矩阵管理"
        subtitle={`共 ${accounts.length} 个账号 · ${onlineCount} 在线`}
        actions={
          <button
            onClick={load}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800
                       px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-700 disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      {error && (
        <div className="mb-4 rounded-lg border border-amber-800/50 bg-amber-900/20 px-4 py-3 text-sm text-amber-400">
          {error}
        </div>
      )}

      {/* ── Search bar ── */}
      <div className="relative mb-4">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
        <input
          type="text"
          placeholder="搜索账号 ID、代理 IP、用户 ID…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-800/60 py-2 pl-9 pr-4
                     text-sm text-slate-200 placeholder-slate-500 focus:outline-none
                     focus:ring-2 focus:ring-indigo-500"
        />
      </div>

      {/* ── Table ── */}
      {loading && accounts.length === 0 ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner message="加载账号列表…" />
        </div>
      ) : (
        <div className="flex-1 overflow-auto rounded-xl border border-slate-800">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-900 text-left text-xs uppercase tracking-wide text-slate-500">
                <th className="px-4 py-3">账号 ID</th>
                <th className="px-4 py-3">平台</th>
                <th className="px-4 py-3">代理 IP</th>
                <th className="px-4 py-3">状态</th>
                <th className="px-4 py-3">活跃会话</th>
                <th className="px-4 py-3">人格配置</th>
                <th className="px-4 py-3 text-center">启用</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filtered.map((acc) => {
                const isSaving = savingId === acc.account_id;
                return (
                  <tr
                    key={acc.account_id}
                    className={`bg-slate-900 transition-colors hover:bg-slate-800/60
                                ${!acc.enabled ? "opacity-50" : ""}`}
                  >
                    {/* Account ID */}
                    <td className="px-4 py-3 font-mono text-indigo-300">
                      {acc.account_id}
                    </td>

                    {/* Region badge */}
                    <td className="px-4 py-3">
                      <span className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium
                                       bg-slate-800 text-slate-300 border border-slate-700">
                        <Globe2 size={11} />
                        {acc.region === "feishu" ? "飞书" : "Lark"}
                      </span>
                    </td>

                    {/* Proxy IP */}
                    <td className="px-4 py-3 font-mono text-slate-400 text-xs">
                      {acc.proxy_ip ?? (
                        <span className="text-slate-600">无代理</span>
                      )}
                    </td>

                    {/* Status */}
                    <td className="px-4 py-3">
                      <StatusBadge status={acc.status} />
                    </td>

                    {/* Active sessions */}
                    <td className="px-4 py-3 tabular-nums text-slate-400">
                      {acc.active_sessions}
                    </td>

                    {/* Persona select */}
                    <td className="px-4 py-3">
                      <PersonaSelect
                        options={PERSONAS}
                        value={acc.persona_id}
                        onChange={(v) => handlePersonaChange(acc.account_id, v)}
                        disabled={isSaving || !acc.enabled}
                      />
                    </td>

                    {/* Enable toggle */}
                    <td className="px-4 py-3 text-center">
                      <button
                        disabled={isSaving}
                        onClick={() => handleToggle(acc.account_id, !acc.enabled)}
                        className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs
                                   transition-colors disabled:opacity-50
                                   ${acc.enabled
                                     ? "border border-emerald-700/60 bg-emerald-900/30 text-emerald-400 hover:bg-emerald-900/50"
                                     : "border border-slate-700 bg-slate-800 text-slate-500 hover:bg-slate-700"
                                   }`}
                        title={acc.enabled ? "点击停用" : "点击启用"}
                      >
                        {acc.enabled
                          ? <><Wifi size={12} /> 启用</>
                          : <><WifiOff size={12} /> 停用</>
                        }
                      </button>
                    </td>
                  </tr>
                );
              })}

              {filtered.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-16 text-center text-sm text-slate-600">
                    未找到匹配的账号
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
