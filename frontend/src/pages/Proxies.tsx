import { useCallback, useEffect, useState } from "react";
import {
  Plus, RefreshCw, Pencil, Trash2, Link2, Activity, Globe2, ShieldCheck,
} from "lucide-react";
import {
  checkProxy, createProxy, deleteProxy, fetchProxies, updateProxy,
} from "../api/client";
import type { Proxy, ProxyPayload } from "../types";
import PageHeader from "../components/PageHeader";
import Spinner from "../components/Spinner";
import ConfirmDialog from "../components/ConfirmDialog";
import ProxyFormModal from "../components/ProxyFormModal";

const schemeBadge: Record<Proxy["scheme"], string> = {
  http: "bg-sky-900/40 text-sky-400 border-sky-800/50",
  https: "bg-violet-900/40 text-violet-400 border-violet-800/50",
  socks5: "bg-amber-900/40 text-amber-400 border-amber-800/50",
};

export default function Proxies() {
  const [proxies, setProxies] = useState<Proxy[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Proxy | null>(null);
  const [formBusy, setFormBusy] = useState(false);

  const [deleting, setDeleting] = useState<Proxy | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const [checking, setChecking] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProxies(await fetchProxies());
    } catch {
      setError("无法连接后端，显示模拟数据");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const openCreate = () => {
    setEditing(null);
    setFormOpen(true);
  };
  const openEdit = (p: Proxy) => {
    setEditing(p);
    setFormOpen(true);
  };

  const handleFormSubmit = async (payload: ProxyPayload) => {
    setFormBusy(true);
    try {
      if (editing) {
        const updated = await updateProxy(editing.proxy_id, payload);
        setProxies((prev) => prev.map((p) => (p.proxy_id === updated.proxy_id ? updated : p)));
      } else {
        const created = await createProxy(payload);
        setProxies((prev) => [created, ...prev]);
      }
      setFormOpen(false);
    } finally {
      setFormBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    try {
      await deleteProxy(deleting.proxy_id);
      setProxies((prev) => prev.filter((p) => p.proxy_id !== deleting.proxy_id));
      setDeleting(null);
    } catch {
      // mock layer already surfaced a toast
    } finally {
      setDeleteBusy(false);
    }
  };

  const handleCheck = async (id: string) => {
    setChecking(id);
    try {
      const updated = await checkProxy(id);
      setProxies((prev) => prev.map((p) => (p.proxy_id === id ? updated : p)));
    } catch {
      /* toast already shown */
    } finally {
      setChecking(null);
    }
  };

  const boundTotal = proxies.reduce((s, p) => s + p.bound_accounts.length, 0);

  return (
    <div className="px-8 pb-8">
      <PageHeader
        title="代理网络配置"
        subtitle={`共 ${proxies.length} 条代理 · ${boundTotal} 个账号已绑定`}
        actions={
          <div className="flex items-center gap-2">
            <button
              onClick={load}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800
                         px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-700 disabled:opacity-50"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              刷新
            </button>
            <button
              onClick={openCreate}
              className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5
                         text-sm font-medium text-white hover:bg-indigo-500"
            >
              <Plus size={14} />
              新增代理
            </button>
          </div>
        }
      />

      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-amber-800/50
                        bg-amber-900/20 px-4 py-3 text-sm text-amber-400">
          <ShieldCheck size={15} />
          {error}
        </div>
      )}

      {loading && proxies.length === 0 ? (
        <div className="flex items-center justify-center py-20">
          <Spinner message="加载代理池…" />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {proxies.map((p) => {
            const isBusy = checking === p.proxy_id;
            return (
              <div
                key={p.proxy_id}
                className="rounded-xl border border-slate-800 bg-slate-900 p-5"
              >
                {/* Header */}
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="rounded-lg bg-slate-800 p-2 text-indigo-400">
                      <Globe2 size={16} />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm text-slate-100">{p.proxy_id}</span>
                        <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${schemeBadge[p.scheme]}`}>
                          {p.scheme}
                        </span>
                        <span className="rounded-md bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                          {p.country_code || "—"}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-xs text-slate-500">
                        {p.host}:{p.port}
                        {p.username ? ` · ${p.username}` : " · 免认证"}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      onClick={() => handleCheck(p.proxy_id)}
                      disabled={isBusy}
                      className="flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800 px-2 py-1
                                 text-xs text-slate-300 hover:bg-slate-700 disabled:opacity-50"
                      title="测试连通性"
                    >
                      <Activity size={12} className={isBusy ? "animate-spin" : ""} />
                      {isBusy ? "测试中" : "测试"}
                    </button>
                    <button
                      onClick={() => openEdit(p)}
                      className="rounded-md border border-slate-700 bg-slate-800 p-1.5
                                 text-slate-300 hover:bg-slate-700"
                      title="编辑"
                    >
                      <Pencil size={13} />
                    </button>
                    <button
                      onClick={() => setDeleting(p)}
                      className="rounded-md border border-slate-700 bg-slate-800 p-1.5
                                 text-slate-400 hover:bg-slate-700 hover:text-red-400"
                      title="删除"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>

                {/* Bound accounts */}
                <div className="mt-4 border-t border-slate-800 pt-4">
                  <div className="mb-2 flex items-center gap-1.5 text-xs text-slate-500">
                    <Link2 size={12} />
                    绑定账号
                    <span className="rounded-full bg-slate-800 px-1.5 text-[10px] text-slate-400">
                      {p.bound_accounts.length}
                    </span>
                  </div>
                  {p.bound_accounts.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {p.bound_accounts.map((a) => (
                        <span
                          key={a}
                          className="rounded-md border border-slate-700 bg-slate-800/60 px-2 py-0.5
                                     font-mono text-xs text-indigo-300"
                        >
                          {a}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-600">暂无账号绑定此代理</p>
                  )}
                </div>

                {p.last_checked_at && (
                  <p className="mt-3 text-[11px] text-slate-600">
                    最近测试：{new Date(p.last_checked_at).toLocaleString("zh-CN", { hour12: false })}
                  </p>
                )}
              </div>
            );
          })}

          {proxies.length === 0 && !loading && (
            <div className="col-span-full py-16 text-center text-sm text-slate-600">
              代理池为空，点击上方「新增代理」添加第一条规则
            </div>
          )}
        </div>
      )}

      {/* Modals */}
      <ProxyFormModal
        open={formOpen}
        editing={editing}
        onClose={() => setFormOpen(false)}
        onSubmit={handleFormSubmit}
        busy={formBusy}
      />

      <ConfirmDialog
        open={!!deleting}
        title={`删除代理 ${deleting?.proxy_id ?? ""}`}
        danger
        busy={deleteBusy}
        confirmLabel="确认删除"
        body={
          deleting && deleting.bound_accounts.length > 0 ? (
            <span>
              该代理仍被 <b className="text-slate-200">{deleting.bound_accounts.length}</b> 个账号绑定
              （{deleting.bound_accounts.join("、")}）。删除后这些账号将变为直连出网。
            </span>
          ) : (
            "删除后该代理规则将不可恢复，已绑定的账号会失去出口。"
          )
        }
        onConfirm={handleDelete}
        onCancel={() => setDeleting(null)}
      />
    </div>
  );
}
