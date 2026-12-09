import { useEffect, useState } from "react";
import Modal from "./Modal";
import { Field, TextInput, SelectInput } from "./FormField";
import { Loader2 } from "lucide-react";
import type { Proxy, ProxyPayload, ProxyScheme, Region } from "../types";

interface Props {
  open: boolean;
  editing: Proxy | null;
  onClose: () => void;
  onSubmit: (payload: ProxyPayload) => Promise<void>;
  busy?: boolean;
}

function toForm(p: Proxy | null): ProxyPayload {
  if (p)
    return {
      proxy_id: p.proxy_id,
      scheme: p.scheme,
      host: p.host,
      port: p.port,
      username: p.username,
      password: p.password,
      sticky_session_id: p.sticky_session_id,
      region: p.region,
      country_code: p.country_code,
    };
  return {
    proxy_id: "",
    scheme: "http",
    host: "",
    port: 7890,
    username: null,
    password: null,
    sticky_session_id: "",
    region: "feishu",
    country_code: "CN",
  };
}

export default function ProxyFormModal({
  open,
  editing,
  onClose,
  onSubmit,
  busy,
}: Props) {
  const [form, setForm] = useState<ProxyPayload>(toForm(editing));
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (open) {
      setForm(toForm(editing));
      setErrors({});
    }
  }, [open, editing]);

  const set = <K extends keyof ProxyPayload>(k: K, v: ProxyPayload[K]) =>
    setForm((f) => ({ ...f, [k]: v }));

  const validate = () => {
    const e: Record<string, string> = {};
    if (!form.proxy_id.trim()) e.proxy_id = "代理 ID 不能为空";
    if (!form.host.trim()) e.host = "主机地址不能为空";
    if (!form.port || form.port < 1 || form.port > 65535) e.port = "端口需在 1-65535 之间";
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const handleSave = async () => {
    if (!validate()) return;
    const payload: ProxyPayload = {
      ...form,
      proxy_id: form.proxy_id.trim(),
      host: form.host.trim(),
      username: form.username?.trim() ? form.username.trim() : null,
      password: form.password?.trim() ? form.password.trim() : null,
      sticky_session_id: form.sticky_session_id?.trim() || form.proxy_id.trim(),
    };
    await onSubmit(payload);
  };

  return (
    <Modal
      open={open}
      title={editing ? `编辑代理 ${editing.proxy_id}` : "新增代理"}
      subtitle="配置一条出站代理规则，可被多个账号绑定复用"
      onClose={onClose}
      widthClass="max-w-xl"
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
            {editing ? "保存修改" : "创建代理"}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <Field
            label="代理 ID"
            error={errors.proxy_id}
            hint={editing ? "创建后不可修改" : "唯一标识，会被账号引用"}
          >
            <TextInput
              value={form.proxy_id}
              disabled={!!editing}
              invalid={!!errors.proxy_id}
              placeholder="e.g. proxy_cn_sz_02"
              onChange={(e) => set("proxy_id", e.target.value)}
            />
          </Field>

          <Field label="协议">
            <SelectInput
              value={form.scheme}
              onChange={(e) => set("scheme", e.target.value as ProxyScheme)}
            >
              <option value="http">HTTP</option>
              <option value="https">HTTPS</option>
              <option value="socks5">SOCKS5</option>
            </SelectInput>
          </Field>
        </div>

        <div className="grid grid-cols-3 gap-4">
          <Field label="主机 / IP" error={errors.host}>
            <TextInput
              value={form.host}
              invalid={!!errors.host}
              placeholder="101.229.6.11"
              onChange={(e) => set("host", e.target.value)}
            />
          </Field>
          <Field label="端口" error={errors.port}>
            <TextInput
              type="number"
              value={form.port}
              invalid={!!errors.port}
              onChange={(e) => set("port", Number(e.target.value))}
            />
          </Field>
          <Field label="地区">
            <SelectInput
              value={form.region}
              onChange={(e) => set("region", e.target.value as Region)}
            >
              <option value="feishu">飞书 (CN)</option>
              <option value="lark">Lark (Global)</option>
            </SelectInput>
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Field label="代理账号" hint="可选">
            <TextInput
              value={form.username ?? ""}
              placeholder="user-session-xx"
              onChange={(e) => set("username", e.target.value || null)}
            />
          </Field>
          <Field label="代理密码" hint="可选">
            <TextInput
              type="password"
              value={form.password ?? ""}
              placeholder="••••••"
              onChange={(e) => set("password", e.target.value || null)}
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Field label="粘性会话 ID" hint="同一会话复用同一出口 IP">
            <TextInput
              value={form.sticky_session_id}
              placeholder="自动生成（默认同代理 ID）"
              onChange={(e) => set("sticky_session_id", e.target.value)}
            />
          </Field>
          <Field label="国家码">
            <TextInput
              value={form.country_code}
              placeholder="CN / US / JP"
              onChange={(e) => set("country_code", e.target.value.toUpperCase())}
            />
          </Field>
        </div>
      </div>
    </Modal>
  );
}
