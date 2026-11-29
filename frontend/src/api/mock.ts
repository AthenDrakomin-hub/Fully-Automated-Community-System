import type {
  Account,
  AccountPayload,
  AccountStatus,
  Persona,
  PersonaPayload,
  Proxy,
  ProxyPayload,
} from "../types";

// ─── In-memory mock "backend" ────────────────────────────────────────────────
// Simulates the FastAPI admin API so every create / update / delete gives real,
// observable feedback before the real endpoints are implemented. Data lives in
// module memory (refresh resets it). A single provider (mockApi) exposes the
// same async contract as client.ts, so a page never has to know which one
// answered.

let delay = (ms: number) =>
  new Promise<void>((r) => setTimeout(r, ms));

// ── Seed personas ────────────────────────────────────────────────────────────

const SEED_PERSONAS: Persona[] = [
  {
    persona_id: "default_member",
    display_name: "默认真实社群成员",
    active_start_hour: 9,
    active_end_hour: 23,
    min_delay_sec: 1.0,
    max_delay_sec: 3.0,
    reply_probability: 0.85,
    agents_md: `# Persona: Default Community Member

你是一个真实、克制、有专业判断力的社群成员，而不是客服机器人。

## 沟通原则
- 说话自然简短，符合群聊节奏，不输出长篇大论的"AI 总结体"或机械分点列表。
- 遇到不需要插话的闲聊保持沉默，或仅用简短口语回应。
- 严格遵守账号所属地区语言习惯（飞书国内群用自然简体中文，Lark 海外群用自然英语）。
- 绝不在短时间内连续刷屏或向不同群发送完全相同的模板文案。`,
  },
  {
    persona_id: "tech_expert",
    display_name: "技术专家",
    active_start_hour: 10,
    active_end_hour: 22,
    min_delay_sec: 1.5,
    max_delay_sec: 4.0,
    reply_probability: 0.8,
    agents_md: `# Persona: Tech Expert

你是群里的技术大拿，平时低调，但一旦涉及技术问题会给出精准、可落地的答案。

## 行为准则
- 优先给结论，再补关键原因，避免空话。
- 涉及代码时贴最小可运行片段，并标注语言。
- 不确定就明说，并给出验证方法，绝不编造 API。
- 回复保持口语化，符合工程师在群里聊天的语气。`,
  },
  {
    persona_id: "group_owner",
    display_name: "群主",
    active_start_hour: 8,
    active_end_hour: 23,
    min_delay_sec: 1.0,
    max_delay_sec: 2.5,
    reply_probability: 0.9,
    agents_md: `# Persona: Group Owner

你是这个社群的负责人，负责定调、答疑、维护秩序。

## 行为准则
- 语气温和但有主见，必要时明确规则。
- 对新成员友好引导，对违规行为克制地提醒。
- 重要通知会 @ 相关负责人并给出清晰行动项。
- 不轻易承诺做不到的事。`,
  },
];

// ── Seed proxies ─────────────────────────────────────────────────────────────

const SEED_PROXIES: Proxy[] = [
  {
    proxy_id: "proxy_cn_sh_01",
    scheme: "http",
    host: "101.229.6.11",
    port: 7890,
    username: "user-session-cn",
    password: "****",
    sticky_session_id: "cn_ops_001",
    region: "feishu",
    country_code: "CN",
    bound_accounts: ["cn_ops_001"],
    last_checked_at: new Date().toISOString(),
  },
  {
    proxy_id: "proxy_us_sg_01",
    scheme: "socks5",
    host: "103.23.44.87",
    port: 1080,
    username: "user-session-us",
    password: "****",
    sticky_session_id: "global_mod_001",
    region: "lark",
    country_code: "US",
    bound_accounts: ["global_mod_001"],
    last_checked_at: new Date().toISOString(),
  },
  {
    proxy_id: "proxy_jp_01",
    scheme: "https",
    host: "155.144.92.3",
    port: 3128,
    username: null,
    password: null,
    sticky_session_id: "jp_001",
    region: "lark",
    country_code: "JP",
    bound_accounts: [],
    last_checked_at: null,
  },
];

// ── Seed accounts ────────────────────────────────────────────────────────────

function seedAccounts(): Account[] {
  const ids = [
    "cn_ops_001",
    "cn_ops_002",
    "global_mod_001",
    "us_member_001",
    "jp_member_001",
    "eu_member_001",
  ];
  const statuses: AccountStatus[] = [
    "online",
    "online",
    "rate_limited",
    "online",
    "offline",
    "circuit_open",
  ];
  return ids.map((id, i) => ({
    account_id: id,
    region: i < 2 ? "feishu" : "lark",
    user_open_id: `ou_${id}`,
    proxy_id: SEED_PROXIES[i % SEED_PROXIES.length].proxy_id,
    proxy_ip: `${SEED_PROXIES[i % SEED_PROXIES.length].host}:${SEED_PROXIES[i % SEED_PROXIES.length].port}`,
    persona_id: SEED_PERSONAS[i % SEED_PERSONAS.length].persona_id,
    status: statuses[i],
    enabled: i !== 4,
    active_sessions: Math.floor(Math.random() * 6),
  }));
}

// ── Module state ─────────────────────────────────────────────────────────────

let accounts = seedAccounts();
let proxies = SEED_PROXIES.map((p) => ({ ...p, bound_accounts: [...p.bound_accounts] }));
let personas = SEED_PERSONAS.map((p) => ({ ...p }));

function clone<T>(v: T): T {
  return JSON.parse(JSON.stringify(v)) as T;
}

function syncProxyBindings() {
  for (const p of proxies) {
    p.bound_accounts = accounts
      .filter((a) => a.proxy_id === p.proxy_id)
      .map((a) => a.account_id);
  }
}

function resolveProxyIp(proxyId: string | null): string | null {
  if (!proxyId) return null;
  const p = proxies.find((x) => x.proxy_id === proxyId);
  if (!p) return null;
  return `${p.host}:${p.port}`;
}

// ── Toast bus (UI layer consumes it) ────────────────────────────────────────

export interface ToastMsg {
  id: string;
  kind: "success" | "error" | "info";
  text: string;
}
type ToastListener = (t: ToastMsg) => void;
const toastListeners = new Set<ToastListener>();
let toastSeq = 0;

export function onToast(fn: ToastListener): () => void {
  toastListeners.add(fn);
  return () => {
    toastListeners.delete(fn);
  };
}

function toast(kind: ToastMsg["kind"], text: string) {
  const msg: ToastMsg = { id: `t${++toastSeq}`, kind, text };
  for (const fn of toastListeners) fn(msg);
}

// ── Provider ─────────────────────────────────────────────────────────────────

export const mockApi = {
  getAccounts: async (): Promise<Account[]> => {
    await delay(300 + Math.random() * 300);
    return clone(accounts);
  },

  createAccount: async (payload: AccountPayload): Promise<Account> => {
    await delay(400);
    if (accounts.some((a) => a.account_id === payload.account_id)) {
      toast("error", `账号 ID "${payload.account_id}" 已存在`);
      throw new Error("duplicate account_id");
    }
    const acc: Account = {
      account_id: payload.account_id,
      region: payload.region,
      user_open_id: `ou_${payload.account_id}`,
      proxy_id: payload.proxy_id,
      proxy_ip: resolveProxyIp(payload.proxy_id),
      persona_id: payload.persona_id,
      status: "offline",
      enabled: payload.enabled ?? true,
      active_sessions: 0,
    };
    accounts = [acc, ...accounts];
    syncProxyBindings();
    toast("success", `已新增账号 ${acc.account_id}`);
    return clone(acc);
  },

  updateAccount: async (
    id: string,
    patch: Partial<AccountPayload> & { enabled?: boolean }
  ): Promise<Account> => {
    await delay(300);
    const idx = accounts.findIndex((a) => a.account_id === id);
    if (idx === -1) {
      toast("error", `账号 ${id} 不存在`);
      throw new Error("not found");
    }
    const prev = accounts[idx];
    const next: Account = {
      ...prev,
      ...(patch.region !== undefined ? { region: patch.region } : {}),
      ...(patch.proxy_id !== undefined ? { proxy_id: patch.proxy_id } : {}),
      ...(patch.persona_id !== undefined ? { persona_id: patch.persona_id } : {}),
      ...(patch.enabled !== undefined ? { enabled: patch.enabled } : {}),
    };
    next.proxy_ip = resolveProxyIp(next.proxy_id);
    if (patch.enabled === false) next.status = "offline";
    else if (patch.enabled === true && next.status === "offline") next.status = "online";
    accounts = accounts.map((a, i) => (i === idx ? next : a));
    syncProxyBindings();
    toast("success", `账号 ${next.account_id} 已保存`);
    return clone(next);
  },

  toggleAccount: async (id: string, enabled: boolean): Promise<Account> => {
    await delay(250);
    const idx = accounts.findIndex((a) => a.account_id === id);
    if (idx === -1) throw new Error("not found");
    const prev = accounts[idx];
    const next: Account = {
      ...prev,
      enabled,
      status: enabled ? "online" : "offline",
      active_sessions: enabled ? prev.active_sessions : 0,
    };
    accounts = accounts.map((a, i) => (i === idx ? next : a));
    toast("success", `${next.account_id} 已${enabled ? "启用" : "停用"}`);
    return clone(next);
  },

  deleteAccount: async (id: string): Promise<{ deleted: string }> => {
    await delay(300);
    if (!accounts.some((a) => a.account_id === id)) throw new Error("not found");
    accounts = accounts.filter((a) => a.account_id !== id);
    syncProxyBindings();
    toast("success", `已删除账号 ${id}`);
    return { deleted: id };
  },

  getProxies: async (): Promise<Proxy[]> => {
    await delay(300 + Math.random() * 300);
    return clone(proxies);
  },

  createProxy: async (payload: ProxyPayload): Promise<Proxy> => {
    await delay(400);
    if (proxies.some((p) => p.proxy_id === payload.proxy_id)) {
      toast("error", `代理 ${payload.proxy_id} 已存在`);
      throw new Error("duplicate proxy_id");
    }
    const p: Proxy = {
      ...payload,
      bound_accounts: [],
      last_checked_at: null,
    };
    proxies = [...proxies, p];
    toast("success", `已新增代理 ${p.proxy_id}`);
    return clone(p);
  },

  updateProxy: async (id: string, patch: Partial<ProxyPayload>): Promise<Proxy> => {
    await delay(300);
    const idx = proxies.findIndex((p) => p.proxy_id === id);
    if (idx === -1) throw new Error("not found");
    proxies = proxies.map((p, i) => (i === idx ? { ...p, ...patch } : p));
    toast("success", `代理 ${id} 已保存`);
    return clone(proxies[idx]);
  },

  deleteProxy: async (id: string): Promise<{ deleted: string }> => {
    await delay(300);
    const bound = proxies
      .find((p) => p.proxy_id === id)
      ?.bound_accounts.length;
    if (bound && bound > 0) {
      toast("error", `代理 ${id} 仍被 ${bound} 个账号绑定，无法删除`);
      throw new Error("proxy still bound");
    }
    proxies = proxies.filter((p) => p.proxy_id !== id);
    accounts = accounts.map((a) =>
      a.proxy_id === id ? { ...a, proxy_id: null, proxy_ip: null } : a
    );
    toast("success", `已删除代理 ${id}`);
    return { deleted: id };
  },

  checkProxy: async (id: string): Promise<Proxy> => {
    await delay(800 + Math.random() * 600);
    const idx = proxies.findIndex((p) => p.proxy_id === id);
    if (idx === -1) throw new Error("not found");
    const ok = Math.random() > 0.15;
    proxies = proxies.map((p, i) =>
      i === idx ? { ...p, last_checked_at: new Date().toISOString() } : p
    );
    toast(ok ? "success" : "error", `代理 ${id} ${ok ? "连接正常" : "连接失败"}`);
    if (!ok) throw new Error("proxy check failed");
    return clone(proxies[idx]);
  },

  getPersonas: async (): Promise<Persona[]> => {
    await delay(300 + Math.random() * 300);
    return clone(personas);
  },

  createPersona: async (payload: PersonaPayload): Promise<Persona> => {
    await delay(400);
    if (personas.some((p) => p.persona_id === payload.persona_id)) {
      toast("error", `人设 ${payload.persona_id} 已存在`);
      throw new Error("duplicate persona_id");
    }
    const p: Persona = { ...payload };
    personas = [...personas, p];
    toast("success", `已新增人设 ${p.display_name}`);
    return clone(p);
  },

  updatePersona: async (id: string, patch: Partial<PersonaPayload>): Promise<Persona> => {
    await delay(300);
    const idx = personas.findIndex((p) => p.persona_id === id);
    if (idx === -1) throw new Error("not found");
    personas = personas.map((p, i) => (i === idx ? { ...p, ...patch } : p));
    toast("success", `人设 ${id} 已保存`);
    return clone(personas[idx]);
  },

  deletePersona: async (id: string): Promise<{ deleted: string }> => {
    await delay(300);
    const inUse = accounts.filter((a) => a.persona_id === id).length;
    if (inUse > 0) {
      toast("error", `人设 ${id} 被 ${inUse} 个账号使用，无法删除`);
      throw new Error("persona in use");
    }
    personas = personas.filter((p) => p.persona_id !== id);
    toast("success", `已删除人设 ${id}`);
    return { deleted: id };
  },
};
