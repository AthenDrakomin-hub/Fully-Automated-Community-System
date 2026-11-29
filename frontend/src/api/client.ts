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
import { mockApi, onToast, ToastMsg } from "./mock";

// ─── Live API plumbing ──────────────────────────────────────────────────────

const BASE = "/api";

async function request<T>(
  path: string,
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE",
  body?: unknown
): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

// ─── Mock fallback wiring ───────────────────────────────────────────────────
// Every read falls back to mock data on network failure so the console is always
// demonstrable. Write operations fall back to the in-memory mock store so
// create / update / delete produce real, observable feedback before the
// backend is wired.

async function readWithFallback<T>(path: string, mock: () => Promise<T>): Promise<T> {
  try {
    return await request<T>(path, "GET");
  } catch {
    return mock();
  }
}

async function writeWithFallback<T>(
  path: string,
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  body: unknown | undefined,
  mock: () => Promise<T>
): Promise<T> {
  try {
    return await request<T>(path, method, body);
  } catch {
    return mock();
  }
}

// ─── Toast bus (consumed by the UI layer) ───────────────────────────────────

export function onAppToast(fn: (t: ToastMsg) => void): () => void {
  return onToast(fn);
}

// ─── Dashboard ──────────────────────────────────────────────────────────────

export const fetchStats = (): Promise<DashboardStats> =>
  readWithFallback("/stats", async () => {
    await new Promise((r) => setTimeout(r, 200));
    return {
      online_accounts: 48,
      total_accounts: 72,
      messages_sent_today: 1_204,
      blocked_today: 37,
      active_sessions: 93,
    };
  });

// ─── Accounts ───────────────────────────────────────────────────────────────

export const fetchAccounts = (): Promise<Account[]> =>
  readWithFallback("/accounts", mockApi.getAccounts);

export const createAccount = (
  payload: AccountPayload
): Promise<Account> =>
  writeWithFallback(
    "/accounts",
    "POST",
    payload,
    () => mockApi.createAccount(payload)
  );

export const updateAccount = (
  account_id: string,
  patch: Partial<AccountPayload> & { enabled?: boolean }
): Promise<Account> =>
  writeWithFallback(
    `/accounts/${encodeURIComponent(account_id)}`,
    "PATCH",
    patch,
    () => mockApi.updateAccount(account_id, patch)
  );

export const toggleAccount = (
  account_id: string,
  enabled: boolean
): Promise<Account> =>
  writeWithFallback(
    `/accounts/${encodeURIComponent(account_id)}/toggle`,
    "PATCH",
    { enabled },
    () => mockApi.toggleAccount(account_id, enabled)
  );

export const deleteAccount = (
  account_id: string
): Promise<{ deleted: string }> =>
  writeWithFallback(
    `/accounts/${encodeURIComponent(account_id)}`,
    "DELETE",
    undefined,
    () => mockApi.deleteAccount(account_id)
  );

// ─── Proxies ────────────────────────────────────────────────────────────────

export const fetchProxies = (): Promise<Proxy[]> =>
  readWithFallback("/proxies", mockApi.getProxies);

export const createProxy = (payload: ProxyPayload): Promise<Proxy> =>
  writeWithFallback(
    "/proxies",
    "POST",
    payload,
    () => mockApi.createProxy(payload)
  );

export const updateProxy = (
  proxy_id: string,
  patch: Partial<ProxyPayload>
): Promise<Proxy> =>
  writeWithFallback(
    `/proxies/${encodeURIComponent(proxy_id)}`,
    "PATCH",
    patch,
    () => mockApi.updateProxy(proxy_id, patch)
  );

export const deleteProxy = (
  proxy_id: string
): Promise<{ deleted: string }> =>
  writeWithFallback(
    `/proxies/${encodeURIComponent(proxy_id)}`,
    "DELETE",
    undefined,
    () => mockApi.deleteProxy(proxy_id)
  );

export const checkProxy = (proxy_id: string): Promise<Proxy> =>
  writeWithFallback(
    `/proxies/${encodeURIComponent(proxy_id)}/check`,
    "POST",
    {},
    () => mockApi.checkProxy(proxy_id)
  );

// ─── Personas ───────────────────────────────────────────────────────────────

export const fetchPersonas = (): Promise<Persona[]> =>
  readWithFallback("/personas", mockApi.getPersonas);

export const createPersona = (payload: PersonaPayload): Promise<Persona> =>
  writeWithFallback(
    "/personas",
    "POST",
    payload,
    () => mockApi.createPersona(payload)
  );

export const updatePersona = (
  persona_id: string,
  patch: Partial<PersonaPayload>
): Promise<Persona> =>
  writeWithFallback(
    `/personas/${encodeURIComponent(persona_id)}`,
    "PATCH",
    patch,
    () => mockApi.updatePersona(persona_id, patch)
  );

export const deletePersona = (
  persona_id: string
): Promise<{ deleted: string }> =>
  writeWithFallback(
    `/personas/${encodeURIComponent(persona_id)}`,
    "DELETE",
    undefined,
    () => mockApi.deletePersona(persona_id)
  );

// ─── Logs ───────────────────────────────────────────────────────────────────

export const fetchRecentLogs = (limit = 200): Promise<LogEntry[]> =>
  readWithFallback(`/logs?limit=${limit}`, async () => {
    // Seed mock log stream when backend is offline.
    await new Promise((r) => setTimeout(r, 150));
    const now = Date.now();
    const levels: LogEntry["level"][] = ["INFO", "INFO", "WARN", "INFO", "ERROR", "DEBUG"];
    const templates = [
      '在群聊 oc_1001 中发送了消息 "好的，稍后跟进"',
      "限流冷却中，跳过本次发送 (chat_cooldown)",
      "OAuth Token 刷新成功",
      "REST 请求失败 status=429, 熔断器触发 (open for 600s)",
      "LRU 驱逐空闲会话 acc_001:oc_1001 (空闲 918s)",
      "WS 重连成功 (尝试 2 次)",
    ];
    return Array.from({ length: 40 }, (_, i) => ({
      id: `mock-log-${i}-${now}`,
      ts: new Date(now - i * 1000).toISOString(),
      level: levels[i % levels.length],
      account_id: i % 6 === 0 ? null : `acc_${String(i + 1).padStart(3, "0")}`,
      chat_id: i % 6 === 0 ? null : `oc_${1000 + i}`,
      message: templates[i % templates.length],
    }));
  });

/**
 * Opens a WebSocket to /ws/logs and calls onEntry on each new LogEntry.
 * Returns a cleanup function. On connection failure, starts a mock interval
 * and returns a single cleanup that stops both the WS and the interval.
 */
export function subscribeToLogs(
  onEntry: (entry: LogEntry) => void,
  onError?: (err: Event) => void
): () => void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const url = `${proto}://${location.host}/ws/logs`;
  const ws = new WebSocket(url);

  let interval: ReturnType<typeof setInterval> | null = null;
  let counter = 0;

  const startMockStream = () => {
    const levels: LogEntry["level"][] = ["INFO", "INFO", "WARN", "ERROR", "DEBUG"];
    const templates = [
      '在群聊 oc_1001 中发送了消息 "收到了"',
      "限流冷却中，跳过本次发送 (chat_cooldown)",
      "OAuth Token 刷新成功",
      "REST 请求失败 status=429, 熔断器触发 (open for 600s)",
      "LRU 驱逐空闲会话 acc_001:oc_1001 (空闲 918s)",
    ];
    interval = setInterval(() => {
      counter += 1;
      onEntry({
        id: `mock-stream-${counter}-${Date.now()}`,
        ts: new Date().toISOString(),
        level: levels[counter % levels.length],
        account_id: counter % 6 === 0 ? null : `acc_${String(counter + 1).padStart(3, "0")}`,
        chat_id: counter % 6 === 0 ? null : `oc_${1000 + (counter % 50)}`,
        message: templates[counter % templates.length],
      });
    }, 1800);
  };

  ws.onmessage = (ev) => {
    try {
      onEntry(JSON.parse(ev.data as string) as LogEntry);
    } catch {
      /* ignore malformed frames */
    }
  };

  ws.onerror = (err) => {
    if (interval) return;
    startMockStream();
    onError?.(err);
  };

  ws.onclose = () => {
    if (interval) return;
    startMockStream();
  };

  return () => {
    ws.close();
    if (interval) clearInterval(interval);
  };
}
