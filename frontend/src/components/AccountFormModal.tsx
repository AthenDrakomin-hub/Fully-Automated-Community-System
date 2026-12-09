import { useEffect, useState } from "react";
import Modal from "./Modal";
import { Field, TextInput, SelectInput } from "./FormField";
import { Loader2 } from "lucide-react";
import type { Account, AccountPayload, Persona, Proxy, Region } from "../types";

interface Props {
  open: boolean;
  /** null = create mode */
  editing: Account | null;
  proxies: Proxy[];
  personas: Persona[];
  onClose: () => void;
  onSubmit: (payload: AccountPayload) => Promise<void>;
  busy?: boolean;
}

const emptyForm = (): AccountPayload => ({
  account_id: "",
  region: "feishu",
  proxy_id: null,
  persona_id: "",
  enabled: true,
});

export default function AccountFormModal({
  open,
  editing,
  proxies,
  personas,
  onClose,
  onSubmit,
  busy,
}: Props) {
  const [form, setForm] = useState<AccountPayload>(emptyForm);
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!open) return;
    if (editing) {
      setForm({
        account_id: editing.account_id,
        region: editing.region,
        proxy_id: editing.proxy_id,
        persona_id: editing.persona_id,
        enabled: editing.enabled,
      });
    } else {
      setForm(emptyForm());
    }
    setErrors({});
  }, [open, editing]);

  const set = <K extends keyof AccountPayload>(k: K, v: AccountPayload[K]) =>
    setForm((f) => ({ ...f, [k]: v }));

  const validate = (): boolean => {
    const e: Record<string, string> = {};
    if (!form.account_id.trim()) e.account_id = "账号 ID 不能为空";
    if (!form.persona_id) e.persona_id = "请选择人设";
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const handleSave = async () => {
    if (!validate()) return;
    const payload: AccountPayload = {
      ...form,
      account_id: form.account_id.trim(),
    };
    await onSubmit(payload);
  };

  const personaOptions = personas.map((p) => ({
    value: p.persona_id,
    label: p.display_name,
  }));

  return (
    <Modal
      open={open}
      title={editing ? `编辑账号 ${editing.account_id}` : "新增账号"}
      subtitle={editing ? "修改该账号的平台、代理绑定与人设" : "创建一个新的矩阵账号"}
      onClose={onClose}
      footer={
        <>
          <button
            onClick={onClose}
            className="rounded-lg border border-border bg-secondary px-3 py-1.5
                       text-sm text-foreground/85 hover:bg-muted"
          >
            取消
          </button>
          <button
            onClick={handleSave}
            disabled={busy}
            className="flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5
                       text-sm font-medium text-primary-foreground hover:bg-primary disabled:opacity-50"
          >
            {busy && <Loader2 size={14} className="animate-spin" />}
            {editing ? "保存修改" : "创建账号"}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <Field
            label="账号 ID"
            error={errors.account_id}
            hint={editing ? "账号 ID 创建后不可修改" : "唯一标识，建议使用 小写字母_数字"}
          >
            <TextInput
              value={form.account_id}
              disabled={!!editing}
              invalid={!!errors.account_id}
              placeholder="e.g. cn_ops_007"
              onChange={(e) => set("account_id", e.target.value)}
            />
          </Field>

          <Field label="所属平台">
            <SelectInput
              value={form.region}
              onChange={(e) => set("region", e.target.value as Region)}
            >
              <option value="feishu">飞书 (Feishu)</option>
              <option value="lark">Lark</option>
            </SelectInput>
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Field
            label="绑定代理 IP"
            hint="不选择表示直连出网"
          >
            <SelectInput
              value={form.proxy_id ?? ""}
              onChange={(e) =>
                set("proxy_id", e.target.value === "" ? null : e.target.value)
              }
            >
              <option value="">无代理（直连）</option>
              {proxies.map((p) => (
                <option key={p.proxy_id} value={p.proxy_id}>
                  {p.host}:{p.port} · {p.region}
                </option>
              ))}
            </SelectInput>
          </Field>

          <Field
            label="选择人设"
            error={errors.persona_id}
          >
            <SelectInput
              value={form.persona_id}
              invalid={!!errors.persona_id}
              onChange={(e) => set("persona_id", e.target.value)}
            >
              <option value="">选择人设…</option>
              {personaOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </SelectInput>
          </Field>
        </div>

        <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border bg-secondary/40 px-3 py-2.5">
          <input
            type="checkbox"
            checked={!!form.enabled}
            onChange={(e) => set("enabled", e.target.checked)}
            className="h-4 w-4 rounded border-border bg-card accent-primary"
          />
          <span className="text-sm text-foreground/85">
            创建后立即启用该账号
            <span className="ml-1 text-xs text-muted-foreground">
              （可随时在列表中启停）
            </span>
          </span>
        </label>
      </div>
    </Modal>
  );
}
