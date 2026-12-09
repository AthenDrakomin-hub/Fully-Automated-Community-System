import { useCallback, useEffect, useState } from "react";
import {
  RefreshCw, Search, Globe2, Plus, Pencil, Trash2,
} from "lucide-react";
import {
  createAccount, deleteAccount, fetchAccounts, fetchPersonas, fetchProxies,
  reportError, toggleAccount, updateAccount,
} from "../api/client";
import { toast } from "sonner";
import type { Account, AccountPayload, Persona, Proxy } from "../types";
import PageHeader from "../components/PageHeader";
import StatusBadge from "../components/StatusBadge";
import Spinner from "../components/Spinner";
import ConfirmDialog from "../components/ConfirmDialog";
import AccountFormModal from "../components/AccountFormModal";
import Toggle from "../components/Toggle";

export default function Accounts() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [proxies, setProxies] = useState<Proxy[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Account | null>(null);
  const [formBusy, setFormBusy] = useState(false);

  const [deleting, setDeleting] = useState<Account | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [acc, per, prox] = await Promise.all([
        fetchAccounts(),
        fetchPersonas(),
        fetchProxies(),
      ]);
      setAccounts(acc);
      setPersonas(per);
      setProxies(prox);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "账号列表加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const openCreate = () => {
    setEditing(null);
    setFormOpen(true);
  };
  const openEdit = (a: Account) => {
    setEditing(a);
    setFormOpen(true);
  };

  const handleFormSubmit = async (payload: AccountPayload) => {
    setFormBusy(true);
    try {
      if (editing) {
        const updated = await updateAccount(editing.account_id, {
          region: payload.region,
          proxy_id: payload.proxy_id,
          persona_id: payload.persona_id,
          enabled: payload.enabled,
        });
        setAccounts((prev) => prev.map((a) => (a.account_id === updated.account_id ? updated : a)));
        toast.success(`已保存 ${updated.account_id}`);
      } else {
        const created = await createAccount(payload);
        setAccounts((prev) => [created, ...prev]);
        toast.success(`已新增账号 ${created.account_id}`);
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
      await deleteAccount(deleting.account_id);
      setAccounts((prev) => prev.filter((a) => a.account_id !== deleting.account_id));
      toast.success(`已删除 ${deleting.account_id}`);
      setDeleting(null);
    } catch (err) {
      reportError(err);
    } finally {
      setDeleteBusy(false);
    }
  };

  const handleToggle = async (acc: Account) => {
    setBusyId(acc.account_id);
    const next = !acc.enabled;
    setAccounts((prev) =>
      prev.map((a) =>
        a.account_id === acc.account_id
          ? { ...a, enabled: next, status: next ? "online" : "offline" }
          : a
      )
    );
    try {
      const updated = await toggleAccount(acc.account_id, next);
      setAccounts((prev) => prev.map((a) => (a.account_id === updated.account_id ? updated : a)));
      toast.success(`${updated.account_id} 已${next ? "启用" : "停用"}`);
    } catch (err) {
      // 失败必须回滚乐观更新，否则界面会撒谎
      setAccounts((prev) =>
        prev.map((a) =>
          a.account_id === acc.account_id
            ? { ...a, enabled: acc.enabled, status: acc.status }
            : a
        )
      );
      reportError(err);
    } finally {
      setBusyId(null);
    }
  };

  const personaLabel = (id: string): string => {
    const found = personas.find((p) => p.persona_id === id);
    return found ? found.display_name : id;
  };

  const filtered = accounts.filter((a) => {
    const q = search.toLowerCase();
    return (
      a.account_id.toLowerCase().includes(q) ||
      (a.proxy_ip ?? "").toLowerCase().includes(q) ||
      a.user_open_id.toLowerCase().includes(q) ||
      (a.proxy_id ?? "").toLowerCase().includes(q)
    );
  });

  const onlineCount = accounts.filter((a) => a.status === "online").length;

  return (
    <div className="flex flex-col h-full px-8 pb-8">
      <PageHeader
        title="账号矩阵管理"
        subtitle={`共 ${accounts.length} 个账号 · ${onlineCount} 在线`}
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
              新增账号
            </button>
          </div>
        }
      />

      {error && (
        <div className="mb-4 rounded-lg border border-warning/50 bg-warning/20 px-4 py-3 text-sm text-warning">
          {error}
        </div>
      )}

      {/* ── Search bar ── */}
      <div className="relative mb-4">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
        <input
          type="text"
          placeholder="搜索账号 ID、代理、人设、用户 ID…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-lg border border-border bg-secondary/60 py-2 pl-9 pr-4
                     text-sm text-foreground placeholder:text-muted-foreground focus:outline-none
                     focus:ring-2 focus:ring-ring"
        />
      </div>

      {/* ── Table ── */}
      {loading && accounts.length === 0 ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner message="加载账号列表…" />
        </div>
      ) : (
        <div className="flex-1 overflow-auto rounded-xl border border-border">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-card text-left text-xs uppercase tracking-wide text-muted-foreground">
                <th className="px-4 py-3">账号</th>
                <th className="px-4 py-3">平台</th>
                <th className="px-4 py-3">代理 / 人设</th>
                <th className="px-4 py-3">状态</th>
                <th className="px-4 py-3 text-center">会话</th>
                <th className="px-4 py-3 text-center">启用</th>
                <th className="px-4 py-3 text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {filtered.map((acc) => {
                const isBusy = busyId === acc.account_id;
                return (
                  <tr
                    key={acc.account_id}
                    className={`bg-card transition-colors hover:bg-secondary/60
                                 ${!acc.enabled ? "opacity-60" : ""}`}
                  >
                    <td className="px-4 py-3">
                      <div className="font-mono text-primary">{acc.account_id}</div>
                      <div className="mt-0.5 font-mono text-xs text-muted-foreground/70">{acc.user_open_id}</div>
                    </td>

                    <td className="px-4 py-3">
                      <span className="inline-flex items-center gap-1 rounded-md border border-border
                                       bg-secondary px-2 py-0.5 text-xs font-medium text-foreground/85">
                        <Globe2 size={11} />
                        {acc.region === "feishu" ? "飞书" : "Lark"}
                      </span>
                    </td>

                    <td className="px-4 py-3">
                      <div className="flex flex-col gap-1">
                        <span className="font-mono text-xs text-muted-foreground">
                          {acc.proxy_id ? acc.proxy_ip : <span className="text-muted-foreground/70">无代理</span>}
                        </span>
                        <span className="text-xs text-muted-foreground">{personaLabel(acc.persona_id)}</span>
                      </div>
                    </td>

                    <td className="px-4 py-3">
                      <StatusBadge status={acc.status} />
                    </td>

                    <td className="px-4 py-3 text-center tabular-nums text-muted-foreground">
                      {acc.active_sessions}
                    </td>

                    <td className="px-4 py-3 text-center">
                      <div className="flex items-center justify-center">
                        <Toggle
                          checked={acc.enabled}
                          onChange={() => handleToggle(acc)}
                          disabled={isBusy}
                          label={`启用 ${acc.account_id}`}
                        />
                      </div>
                    </td>

                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          onClick={() => openEdit(acc)}
                          className="flex items-center gap-1 rounded-md border border-border bg-secondary
                                     px-2 py-1 text-xs text-foreground/85 hover:bg-muted"
                          title="编辑"
                        >
                          <Pencil size={11} />
                          编辑
                        </button>
                        <button
                          onClick={() => setDeleting(acc)}
                          className="flex items-center gap-1 rounded-md border border-border bg-secondary
                                     px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-destructive"
                          title="删除"
                        >
                          <Trash2 size={11} />
                          删除
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}

              {filtered.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-16 text-center text-sm text-muted-foreground/70">
                    {accounts.length === 0 ? "账号矩阵为空" : "未找到匹配的账号"}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* ── Modals ── */}
      <AccountFormModal
        open={formOpen}
        editing={editing}
        proxies={proxies}
        personas={personas}
        busy={formBusy}
        onClose={() => setFormOpen(false)}
        onSubmit={handleFormSubmit}
      />

      <ConfirmDialog
        open={!!deleting}
        title={`删除账号 ${deleting?.account_id ?? ""}`}
        danger
        busy={deleteBusy}
        confirmLabel="确认删除"
        body={
          <>
            删除后该账号的 OAuth Token、会话缓存与代理绑定将被清除。
            此操作不可恢复。
          </>
        }
        onConfirm={handleDelete}
        onCancel={() => setDeleting(null)}
      />
    </div>
  );
}
