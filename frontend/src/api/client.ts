import {
  Account,
  AccountPayload,
  DashboardStats,
  LogEntry,
  Persona,
  PersonaPayload,
  Proxy,
  ProxyPayload,
} from "../types";
import { toast } from "sonner";

// ─── 真实 API 客户端 ────────────────────────────────────────────────────────
// 约定：任何失败都必须抛出，让页面显示明确错误，绝不静默回退到假数据。
// 开发期由 vite proxy 转发到 127.0.0.1:8000；生产由 FastAPI 同源托管。

const BASE = "/api";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(
  path: string,
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE" = "GET",
  body?: unknown
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("无法连接后端（请确认 `matrix --serve` 已启动）", 0);
  }

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const payload = (await res.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
      else if (Array.isArray(payload.detail)) detail = "参数校验失败";
    } catch {
      /* 非 JSON 错误体，保留状态码 */
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** 页面统一用它把异常转成人话，并弹一次 toast。 */
export function reportError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err);
  toast.error(msg);
  return msg;
}

// ─── Toast 兼容层（旧代码调用 onAppToast，直接转发 Sonner） ─────────────────
export type ToastMsg = { id: string; kind: "success" | "error" | "info"; text: string };

export function onAppToast(fn: (t: ToastMsg) => void): () => void {
  void fn;
  return () => {};
}

// ─── 指标 ──────────────────────────────────────────────────────────────────
export const fetchStats = () => request<DashboardStats>("/stats");

// ─── 账号 ──────────────────────────────────────────────────────────────────
export const fetchAccounts = () => request<Account[]>("/accounts");

export const createAccount = (payload: AccountPayload) =>
  request<Account>("/accounts", "POST", payload);

export const updateAccount = (
  account_id: string,
  patch: Partial<AccountPayload> & { enabled?: boolean }
) => request<Account>(`/accounts/${encodeURIComponent(account_id)}`, "PATCH", patch);

export const toggleAccount = (account_id: string, enabled: boolean) =>
  request<Account>(`/accounts/${encodeURIComponent(account_id)}/toggle`, "PATCH", { enabled });

export const deleteAccount = (account_id: string) =>
  request<{ deleted: string }>(`/accounts/${encodeURIComponent(account_id)}`, "DELETE");

// ─── 代理 ──────────────────────────────────────────────────────────────────
export const fetchProxies = () => request<Proxy[]>("/proxies");

export const createProxy = (payload: ProxyPayload) =>
  request<Proxy>("/proxies", "POST", payload);

export const updateProxy = (proxy_id: string, patch: Partial<ProxyPayload>) =>
  request<Proxy>(`/proxies/${encodeURIComponent(proxy_id)}`, "PATCH", patch);

export const deleteProxy = (proxy_id: string) =>
  request<{ deleted: string }>(`/proxies/${encodeURIComponent(proxy_id)}`, "DELETE");

export const checkProxy = (proxy_id: string) =>
  request<Proxy>(`/proxies/${encodeURIComponent(proxy_id)}/check`, "POST", {});

// ─── 人设 ──────────────────────────────────────────────────────────────────
export const fetchPersonas = () => request<Persona[]>("/personas");

export const createPersona = (payload: PersonaPayload) =>
  request<Persona>("/personas", "POST", payload);

export const updatePersona = (persona_id: string, patch: Partial<PersonaPayload>) =>
  request<Persona>(`/personas/${encodeURIComponent(persona_id)}`, "PATCH", patch);

export const deletePersona = (persona_id: string) =>
  request<{ deleted: string }>(`/personas/${encodeURIComponent(persona_id)}`, "DELETE");

// ─── 日志 ──────────────────────────────────────────────────────────────────
export const fetchRecentLogs = (limit = 200) =>
  request<LogEntry[]>(`/logs?limit=${limit}`);

/**
 * 订阅 /ws/logs。返回清理函数。
 * 连接失败不再伪造日志流——页面会显示「日志通道断开」。
 */
export function subscribeToLogs(
  onEntry: (entry: LogEntry) => void,
  onStatus?: (state: "open" | "closed") => void
): () => void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/logs`);

  ws.onopen = () => onStatus?.("open");
  ws.onmessage = (ev) => {
    try {
      onEntry(JSON.parse(ev.data as string) as LogEntry);
    } catch {
      /* 忽略坏帧 */
    }
  };
  ws.onclose = () => onStatus?.("closed");
  ws.onerror = () => onStatus?.("closed");

  return () => ws.close();
}
