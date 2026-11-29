import type { Account, DashboardStats, LogEntry } from "../types";

const BASE = "/api";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

async function patch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

// ─── Dashboard ────────────────────────────────────────────────────────────────

export const fetchStats = (): Promise<DashboardStats> =>
  get<DashboardStats>("/stats");

// ─── Accounts ────────────────────────────────────────────────────────────────

export const fetchAccounts = (): Promise<Account[]> =>
  get<Account[]>("/accounts");

export const updateAccountPersona = (
  account_id: string,
  persona_id: string
): Promise<Account> =>
  patch<Account>(`/accounts/${encodeURIComponent(account_id)}`, { persona_id });

export const toggleAccount = (
  account_id: string,
  enabled: boolean
): Promise<Account> =>
  patch<Account>(`/accounts/${encodeURIComponent(account_id)}`, { enabled });

// ─── Logs ─────────────────────────────────────────────────────────────────────

export const fetchRecentLogs = (limit = 200): Promise<LogEntry[]> =>
  get<LogEntry[]>(`/logs?limit=${limit}`);

/**
 * Opens a WebSocket to /ws/logs and calls onEntry on each new LogEntry.
 * Returns a cleanup function.
 */
export function subscribeToLogs(
  onEntry: (entry: LogEntry) => void,
  onError?: (err: Event) => void
): () => void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const url = `${proto}://${location.host}/ws/logs`;
  const ws = new WebSocket(url);

  ws.onmessage = (ev) => {
    try {
      const entry = JSON.parse(ev.data as string) as LogEntry;
      onEntry(entry);
    } catch {
      /* ignore malformed frames */
    }
  };

  ws.onerror = onError ?? (() => {});

  return () => ws.close();
}
