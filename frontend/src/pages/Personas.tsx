import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Plus, RefreshCw, Trash2, Save, Users, FileText, Loader2, ShieldCheck,
} from "lucide-react";
import {
  createPersona, deletePersona, fetchPersonas, updatePersona,
} from "../api/client";
import type { Persona } from "../types";
import PageHeader from "../components/PageHeader";
import Spinner from "../components/Spinner";
import ConfirmDialog from "../components/ConfirmDialog";
import MarkdownEditor from "../components/MarkdownEditor";
import { Field, TextInput, SelectInput } from "../components/FormField";

const BLANK: Persona = {
  persona_id: "",
  display_name: "",
  agents_md: "# Persona: 新角色\n\n（在此填写该 Agent 的系统提示词）",
  active_start_hour: 9,
  active_end_hour: 23,
  min_delay_sec: 1.0,
  max_delay_sec: 3.0,
  reply_probability: 0.85,
};

export default function Personas() {
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);

  const [deleting, setDeleting] = useState<Persona | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  // Working copy of the currently-selected persona being edited.
  const [draft, setDraft] = useState<Persona>(BLANK);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchPersonas();
      setPersonas(data);
      if (data.length > 0) {
        setSelectedId((cur) => (cur && data.some((d) => d.persona_id === cur) ? cur : data[0].persona_id));
      }
    } catch {
      setError("无法连接后端，显示模拟数据");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // When selection changes, load its draft.
  useEffect(() => {
    if (selectedId) {
      const found = personas.find((p) => p.persona_id === selectedId);
      if (found) {
        setDraft({ ...found });
        setDirty(false);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const current = useMemo(
    () => personas.find((p) => p.persona_id === selectedId) ?? null,
    [personas, selectedId]
  );

  const inUseCount = useMemo(
    () => (current ? personas.filter((p) => p.persona_id === current.persona_id).length : 0),
    [personas, current]
  );

  const markDirty = () => setDirty(true);

  const handleCreate = async () => {
    const seq = personas.length + 1;
    const id = `persona_${String(seq).padStart(2, "0")}`;
    setCreating(false);
    setCreateBusy(true);
    try {
      const created = await createPersona({
        ...BLANK,
        persona_id: id,
        display_name: `新角色 ${id}`,
      });
      setPersonas((prev) => [...prev, created]);
      setSelectedId(id);
      setDraft({ ...created });
      setDirty(false);
    } finally {
      setCreateBusy(false);
    }
  };

  const handleSave = async () => {
    if (!current) return;
    setSaving(true);
    try {
      const updated = await updatePersona(current.persona_id, {
        display_name: draft.display_name,
        agents_md: draft.agents_md,
        active_start_hour: draft.active_start_hour,
        active_end_hour: draft.active_end_hour,
        min_delay_sec: draft.min_delay_sec,
        max_delay_sec: draft.max_delay_sec,
        reply_probability: draft.reply_probability,
      });
      setPersonas((prev) => prev.map((p) => (p.persona_id === updated.persona_id ? updated : p)));
      setDirty(false);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    try {
      await deletePersona(deleting.persona_id);
      setPersonas((prev) => prev.filter((p) => p.persona_id !== deleting.persona_id));
      if (selectedId === deleting.persona_id) setSelectedId(null);
      setDeleting(null);
    } catch {
      /* toast already shown */
    } finally {
      setDeleteBusy(false);
    }
  };

  const draftErrors =
    !draft.display_name.trim()
      ? { display_name: "显示名称不能为空" }
      : !draft.agents_md.trim()
      ? { agents_md: "System Prompt 不能为空" }
      : {};

  return (
    <div className="flex flex-col h-full px-8 pb-8">
      <PageHeader
        title="人设与提示词配置"
        subtitle={`共 ${personas.length} 个人设 · 用于配置各 Agent 的 System Prompt`}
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
              onClick={() => setCreating(true)}
              className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5
                         text-sm font-medium text-white hover:bg-indigo-500"
            >
              <Plus size={14} />
              新建人设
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

      <div className="mt-2 grid grid-cols-1 gap-4 lg:grid-cols-[300px_1fr] flex-1 min-h-0">
        {/* ── Left: persona list ── */}
        <div className="rounded-xl border border-slate-800 bg-slate-900 flex flex-col min-h-[300px]">
          <div className="border-b border-slate-800 px-4 py-3 text-xs font-medium uppercase tracking-wide text-slate-500">
            人设列表
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {personas.map((p) => {
              const active = p.persona_id === selectedId;
              return (
                <button
                  key={p.persona_id}
                  onClick={() => {
                    if (dirty && current && selectedId !== p.persona_id) {
                      if (!confirm(`有未保存的修改，切换到「${p.display_name}」将丢弃，继续？`)) return;
                    }
                    setSelectedId(p.persona_id);
                    setDirty(false);
                  }}
                  className={`flex w-full items-center gap-2.5 rounded-lg border px-3 py-2.5 text-left
                               transition-colors
                               ${active
                                 ? "border-indigo-700/60 bg-indigo-900/20"
                                 : "border-transparent hover:bg-slate-800/60"}`}
                >
                  <FileText size={14} className={active ? "text-indigo-400" : "text-slate-500"} />
                  <div className="min-w-0 flex-1">
                    <p className={`truncate text-sm ${active ? "text-slate-100" : "text-slate-300"}`}>
                      {p.display_name}
                    </p>
                    <p className="truncate font-mono text-[11px] text-slate-600">{p.persona_id}</p>
                  </div>
                  {dirty && active && (
                    <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" title="未保存" />
                  )}
                </button>
              );
            })}
          </div>
          {creating && (
            <div className="border-t border-slate-800 p-3">
              <div className="flex items-center gap-2 rounded-lg bg-slate-800/60 px-3 py-2 text-xs text-slate-400">
                <Loader2 size={12} className="animate-spin" />
                创建新角色…
              </div>
            </div>
          )}
        </div>

        {/* ── Right: editor ── */}
        <div className="rounded-xl border border-slate-800 bg-slate-900 flex flex-col min-h-[300px]">
          {current ? (
            <>
              <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3">
                <div className="flex items-center gap-2">
                  <Users size={15} className="text-slate-500" />
                  <span className="font-mono text-xs text-slate-500">{current.persona_id}</span>
                  <span className="text-slate-700">·</span>
                  <span className="text-sm text-slate-300">{current.display_name}</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setDeleting(current)}
                    className="flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800
                               px-2 py-1 text-xs text-slate-400 hover:bg-slate-700 hover:text-red-400"
                  >
                    <Trash2 size={12} />
                    删除
                  </button>
                  <button
                    onClick={handleSave}
                    disabled={saving || !dirty}
                    className="flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5
                               text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
                  >
                    {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
                    保存
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto p-5 space-y-5">
                <div className="grid grid-cols-2 gap-4">
                  <Field label="显示名称" error={draftErrors.display_name ? "必填" : undefined}>
                    <TextInput
                      value={draft.display_name}
                      invalid={!!draftErrors.display_name}
                      onChange={(e) => {
                        setDraft((d) => ({ ...d, display_name: e.target.value }));
                        markDirty();
                      }}
                    />
                  </Field>
                  <Field label="System Prompt 字数">
                    <div className="flex items-center gap-2">
                      <div className="flex-1 rounded-md border border-slate-800 bg-slate-800/40 px-3 py-2 text-sm text-slate-400">
                        {draft.agents_md.length} 字符
                      </div>
                    </div>
                  </Field>
                </div>

                <Field label="System Prompt（Markdown）" error={draftErrors.agents_md ? "必填" : undefined}>
                  <MarkdownEditor
                    value={draft.agents_md}
                    onChange={(v) => {
                      setDraft((d) => ({ ...d, agents_md: v }));
                      markDirty();
                    }}
                    minRows={9}
                    placeholder="用 Markdown 描述这个 Agent 的角色与行为准则"
                  />
                </Field>

                <div className="grid grid-cols-4 gap-4">
                  <Field label="活跃开始">
                    <SelectInput
                      value={String(draft.active_start_hour)}
                      onChange={(e) => {
                        setDraft((d) => ({ ...d, active_start_hour: Number(e.target.value) }));
                        markDirty();
                      }}
                    >
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                      ))}
                    </SelectInput>
                  </Field>
                  <Field label="活跃结束">
                    <SelectInput
                      value={String(draft.active_end_hour)}
                      onChange={(e) => {
                        setDraft((d) => ({ ...d, active_end_hour: Number(e.target.value) }));
                        markDirty();
                      }}
                    >
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                      ))}
                    </SelectInput>
                  </Field>
                  <Field label="最小延迟(s)">
                    <TextInput
                      type="number"
                      step="0.5"
                      value={draft.min_delay_sec}
                      onChange={(e) => {
                        setDraft((d) => ({ ...d, min_delay_sec: Number(e.target.value) }));
                        markDirty();
                      }}
                    />
                  </Field>
                  <Field label="最大延迟(s)">
                    <TextInput
                      type="number"
                      step="0.5"
                      value={draft.max_delay_sec}
                      onChange={(e) => {
                        setDraft((d) => ({ ...d, max_delay_sec: Number(e.target.value) }));
                        markDirty();
                      }}
                    />
                  </Field>
                </div>

                <Field label={`回复概率 ${Math.round(draft.reply_probability * 100)}%`} hint="每次被 @ 或收到消息后实际回复的概率">
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={draft.reply_probability}
                    onChange={(e) => {
                      setDraft((d) => ({ ...d, reply_probability: Number(e.target.value) }));
                      markDirty();
                    }}
                    className="w-full accent-indigo-500"
                  />
                </Field>
              </div>
            </>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 text-slate-600">
              {loading ? (
                <Spinner message="加载人设…" />
              ) : (
                <>
                  <FileText size={32} />
                  <p className="text-sm">选择左侧人设开始编辑，或点击「新建人设」</p>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Modals */}
      <ConfirmDialog
        open={!!deleting}
        title={`删除人设 ${deleting?.persona_id ?? ""}`}
        danger
        busy={deleteBusy}
        confirmLabel="确认删除"
        body={
          deleting && inUseCount > 0 ? (
            <span>
              该人设被 <b className="text-slate-200">{inUseCount}</b> 个账号使用，无法删除。请先将这些账号切换到其他人设。
            </span>
          ) : (
            "删除后该人设的系统提示词将不可恢复。"
          )
        }
        onConfirm={handleDelete}
        onCancel={() => setDeleting(null)}
      />

      {/* Create flow — opens as a small inline form on first click */}
      {creating && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-slate-950/70 backdrop-blur-sm" onClick={() => setCreating(false)} />
          <div className="relative z-10 w-full max-w-sm rounded-xl border border-slate-800 bg-slate-900 p-5">
            <h3 className="mb-3 text-sm font-semibold text-slate-100">新建人设</h3>
            <p className="mb-3 text-xs text-slate-500">
              会创建一个空白模板并自动切换过去，然后可在右侧填写 System Prompt。
            </p>
            <div className="flex items-center justify-end gap-2">
              <button
                onClick={() => setCreating(false)}
                className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-700"
              >
                取消
              </button>
              <button
                onClick={handleCreate}
                disabled={createBusy}
                className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5
                           text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                {createBusy ? <Loader2 size={13} className="animate-spin" /> : <Plus size={13} />}
                创建
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
