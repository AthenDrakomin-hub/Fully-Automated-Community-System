import { useCallback, useEffect, useState } from "react";
import {
  Plus, RefreshCw, Pencil, Trash2, Link2, Activity, Globe2, ShieldCheck,
} from "lucide-react";
import {
  checkProxy, createProxy, deleteProxy, fetchProxies, reportError, updateProxy,
} from "../api/client";
import { toast } from "sonner";
import type { Proxy, ProxyPayload } from "../types";
import PageHeader from "../components/PageHeader";
import Spinner from "../components/Spinner";
import ConfirmDialog from "../components/ConfirmDialog";
import ProxyFormModal from "../components/ProxyFormModal";

const schemeBadge: Record<Proxy["scheme"], string> = {
  http: "bg-info/40 text-info border-info/50",
  https: "bg-primary/40 text-primary border-primary/50",
  socks5: "bg-warning/40 text-warning border-warning/50",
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
    try {
      setProxies(await fetchProxies());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '代理列表加载失败');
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
        toast.success(`已保存 ${updated.proxy_id}`);
      } else {
        const created = await createProxy(payload);
        setProxies((prev) => [created, ...prev]);
        toast.success(`已新增代理 ${created.proxy_id}`);
      }
      setFormOpen(false);
    } catch (err) {
      reportError(err);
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
      toast.success(`已删除代理 ${deleting.proxy_id}`);
      setDeleting(null);
    } catch (err) {
      reportError(err);
    } finally {
      setDeleteBusy(false);
    }
  };

  const handleCheck = async (id: string) => {
    setChecking(id);
    try {
      const updated = await checkProxy(id);
      setProxies((prev) => prev.map((p) => (p.proxy_id === id ? updated : p)));
      if (updated.last_check_ok) {
        toast.success(`${id} 拨测通过（${updated.last_check_latency_ms ?? 0}ms）`);
      } else {
        toast.error(`${id} 拨测失败：无法连接 ${updated.host}:${updated.port}`);
      }
    } catch (err) {
      reportError(err);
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
              className="flex items-center gap-1.5 rounded-lg border border-border bg-secondary
                         px-3 py-1.5 text-sm text-foreground/85 hover:bg-muted disabled:opacity-50"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              刷新
            </button>
            <button
              onClick={openCreate}
              className="flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5
                         text-sm font-medium text-primary-foreground hover:bg-primary"
            >
              <Plus size={14} />
              新增代理
            </button>
          </div>
        }
      />

      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-warning/50
                        bg-warning/20 px-4 py-3 text-sm text-warning">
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
                className="rounded-xl border border-border bg-card p-5"
              >
                {/* Header */}
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="rounded-lg bg-secondary p-2 text-primary">
                      <Globe2 size={16} />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm text-foreground">{p.proxy_id}</span>
                        <span className={`rounded-md border px-1.5 py-0.5 text-xs font-semibold uppercase ${schemeBadge[p.scheme]}`}>
                          {p.scheme}
                        </span>
                        <span className="rounded-md bg-secondary px-1.5 py-0.5 text-xs text-muted-foreground">
                          {p.country_code || "—"}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-xs text-muted-foreground">
                        {p.host}:{p.port}
                        {p.username ? ` · ${p.username}` : " · 免认证"}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      onClick={() => handleCheck(p.proxy_id)}
                      disabled={isBusy}
                      className="flex items-center gap-1 rounded-md border border-border bg-secondary px-2 py-1
                                 text-xs text-foreground/85 hover:bg-muted disabled:opacity-50"
                      title="测试连通性"
                    >
                      <Activity size={12} className={isBusy ? "animate-spin" : ""} />
                      {isBusy ? "测试中" : "测试"}
                    </button>
                    <button
                      onClick={() => openEdit(p)}
                      className="rounded-md border border-border bg-secondary p-1.5
                                 text-foreground/85 hover:bg-muted"
                      title="编辑"
                    >
                      <Pencil size={13} />
                    </button>
                    <button
                      onClick={() => setDeleting(p)}
                      className="rounded-md border border-border bg-secondary p-1.5
                                 text-muted-foreground hover:bg-muted hover:text-destructive"
                      title="删除"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>

                {/* Bound accounts */}
                <div className="mt-4 border-t border-border pt-4">
                  <div className="mb-2 flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Link2 size={12} />
                    绑定账号
                    <span className="rounded-full bg-secondary px-1.5 text-xs text-muted-foreground">
                      {p.bound_accounts.length}
                    </span>
                  </div>
                  {p.bound_accounts.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {p.bound_accounts.map((a) => (
                        <span
                          key={a}
                          className="rounded-md border border-border bg-secondary/60 px-2 py-0.5
                                     font-mono text-xs text-primary"
                        >
                          {a}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground/70">暂无账号绑定此代理</p>
                  )}
                </div>

                {p.last_checked_at && (
                  <p className="mt-3 text-xs text-muted-foreground/70">
                    最近测试：{new Date(p.last_checked_at).toLocaleString("zh-CN", { hour12: false })}
                  </p>
                )}
              </div>
            );
          })}

          {proxies.length === 0 && !loading && (
            <div className="col-span-full py-16 text-center text-sm text-muted-foreground/70">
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
              该代理仍被 <b className="text-foreground">{deleting.bound_accounts.length}</b> 个账号绑定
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
