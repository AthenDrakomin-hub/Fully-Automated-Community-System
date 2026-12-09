// ─── Domain Types shared across pages ────────────────────────────────────────

export type Region = "feishu" | "lark";

export type ProxyScheme = "http" | "https" | "socks5";

export interface Proxy {
  proxy_id: string;
  scheme: ProxyScheme;
  host: string;
  port: number;
  username: string | null;
  password: string | null;
  sticky_session_id: string;
  region: Region;
  country_code: string;
  // Denormalized: account_id values that currently reference this proxy.
  bound_accounts: string[];
  last_checked_at: string | null; // ISO or null when never checked
  last_check_ok: boolean | null; // 最近一次 DNS/TCP 拨测结果
  last_check_latency_ms: number | null;
}

export interface Persona {
  persona_id: string;
  display_name: string;
  agents_md: string;            // System prompt (Markdown)
  active_start_hour: number;
  active_end_hour: number;
  min_delay_sec: number;
  max_delay_sec: number;
  reply_probability: number;    // 0..1
}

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

export type AccountStatus = "online" | "offline" | "circuit_open" | "rate_limited";

// ─── Write payloads (create / update) ───────────────────────────────────────

export interface AccountPayload {
  account_id: string;
  region: Region;
  proxy_id: string | null;   // empty = no proxy
  persona_id: string;
  enabled?: boolean;
}

export interface ProxyPayload {
  proxy_id: string;
  scheme: ProxyScheme;
  host: string;
  port: number;
  username: string | null;
  password: string | null;
  sticky_session_id: string;
  region: Region;
  country_code: string;
}

export interface PersonaPayload {
  persona_id: string;
  display_name: string;
  agents_md: string;
  active_start_hour: number;
  active_end_hour: number;
  min_delay_sec: number;
  max_delay_sec: number;
  reply_probability: number;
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
