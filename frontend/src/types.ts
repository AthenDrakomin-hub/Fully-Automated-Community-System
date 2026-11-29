// ─── Domain Types shared across pages ────────────────────────────────────────

export type Region = "feishu" | "lark";

export type AccountStatus = "online" | "offline" | "circuit_open" | "rate_limited";

export interface Account {
  account_id: string;
  region: Region;
  user_open_id: string;
  proxy_id: string | null;
  proxy_ip: string | null;          // Resolved display IP
  persona_id: string;
  status: AccountStatus;
  enabled: boolean;
  active_sessions: number;          // Currently cached (account, chat) sessions
}

export interface DashboardStats {
  online_accounts: number;
  total_accounts: number;
  messages_sent_today: number;
  blocked_today: number;            // Rate-limiter / circuit-breaker blocks
  active_sessions: number;
}

export type LogLevel = "INFO" | "WARN" | "ERROR" | "DEBUG";

export interface LogEntry {
  id: string;
  ts: string;                       // ISO timestamp
  level: LogLevel;
  account_id: string | null;
  chat_id: string | null;
  message: string;
}

// ─── API Response envelope ────────────────────────────────────────────────────

export interface ApiOk<T> {
  ok: true;
  data: T;
}

export interface ApiError {
  ok: false;
  error: string;
}

export type ApiResult<T> = ApiOk<T> | ApiError;
