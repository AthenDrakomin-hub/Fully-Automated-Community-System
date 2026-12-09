"""运行时状态：CRUD、状态机、指标聚合。API 层只与这里对话。"""

from __future__ import annotations

import asyncio
import shutil
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from matrix.api.logbus import LogBus
from matrix.api.schemas import (
    AccountIn,
    AccountOut,
    AccountPatch,
    DashboardStats,
    PersonaIn,
    PersonaOut,
    PersonaPatch,
    ProxyIn,
    ProxyOut,
    ProxyPatch,
    RateLimitOut,
)
from matrix.api.storage import ConfigStore, CounterStore
from matrix.infra.config_manager import ConfigManager
from matrix.models import AccountSpec, PersonaSpec, ProxySpec, RateLimitPolicy, Region

STATUS_LABEL = {
    "online": "在线",
    "offline": "离线",
    "rate_limited": "限流",
    "circuit_open": "熔断中",
}


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass
class RuntimeStatus:
    status: str = "offline"
    reason: str = ""
    since: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ProxyProbe:
    ok: bool
    latency_ms: int
    checked_at: str


class MatrixRuntime:
    """单进程内的矩阵状态。线程内一致，跨进程不共享。"""

    VERSION = "0.2.0"

    def __init__(
        self,
        config_manager: ConfigManager,
        store: ConfigStore,
        counters: CounterStore,
        logbus: LogBus,
    ) -> None:
        self.config_manager = config_manager
        self.store = store
        self.counters = counters
        self.logbus = logbus
        self.started_at = time.monotonic()

        self.accounts: dict[str, AccountSpec] = {
            a.account_id: a for a in store.load_accounts()
        }
        self.proxies: dict[str, ProxySpec] = {
            p.proxy_id: p for p in store.load_proxies()
        }
        self.personas: dict[str, PersonaSpec] = store.load_personas()
        self.statuses: dict[str, RuntimeStatus] = {
            aid: RuntimeStatus() for aid in self.accounts
        }
        self.probes: dict[str, ProxyProbe] = {}
        self._orchestrator = None  # 可选注入，用于取活跃会话数

    # ── 装配 ────────────────────────────────────────────────────────────────
    def attach_orchestrator(self, orchestrator) -> None:
        self._orchestrator = orchestrator

    # ── 账号 ────────────────────────────────────────────────────────────────
    def list_accounts(self) -> list[AccountOut]:
        return [self._account_out(a) for a in self.accounts.values()]

    def _account_out(self, acc: AccountSpec) -> AccountOut:
        proxy = self.proxies.get(acc.proxy_id) if acc.proxy_id else None
        st = self.statuses.get(acc.account_id, RuntimeStatus())
        return AccountOut(
            account_id=acc.account_id,
            region=acc.region.value,  # type: ignore[arg-type]
            user_open_id=acc.user_open_id,
            proxy_id=acc.proxy_id,
            proxy_ip=f"{proxy.host}:{proxy.port}" if proxy else None,
            persona_id=acc.persona_id,
            status=st.status,  # type: ignore[arg-type]
            enabled=acc.enabled,
            active_sessions=self._session_count(acc.account_id),
            has_token=self._has_token(acc.account_id),
            app_id_masked=_mask(acc.app_id),
        )

    def _session_count(self, account_id: str) -> int:
        if self._orchestrator is None:
            return 0
        try:
            return sum(
                1 for key in self._orchestrator._cache.keys() if key[0] == account_id  # noqa: SLF001
            )
        except Exception:
            return 0

    def _has_token(self, account_id: str) -> bool:
        paths = self.config_manager.get_profile_paths(account_id)
        return paths.oauth_token_file.exists()

    def create_account(self, payload: AccountIn) -> AccountOut:
        if payload.account_id in self.accounts:
            raise Conflict(f"账号 ID「{payload.account_id}」已存在")
        if payload.proxy_id and payload.proxy_id not in self.proxies:
            raise NotFound(f"代理「{payload.proxy_id}」不存在")

        acc = AccountSpec(
            account_id=payload.account_id,
            region=_as_region(payload.region),
            app_id=payload.app_id,
            app_secret=payload.app_secret,
            user_open_id=payload.user_open_id,
            proxy_id=payload.proxy_id,
            persona_id=payload.persona_id,
            timezone=payload.timezone,
            locale=payload.locale,
            enabled=payload.enabled,
        )
        self.accounts[acc.account_id] = acc
        self.statuses[acc.account_id] = RuntimeStatus(status="offline", reason="待授权")
        self._persist_accounts()
        self.config_manager.get_profile_paths(acc.account_id)
        self.logbus.emit(f"新增账号 {acc.account_id}", account_id=acc.account_id)
        return self._account_out(acc)

    def update_account(self, account_id: str, patch: AccountPatch) -> AccountOut:
        acc = self.accounts.get(account_id)
        if acc is None:
            raise NotFound(f"账号「{account_id}」不存在")

        data = {
            "account_id": acc.account_id,
            "region": acc.region,
            "app_id": acc.app_id,
            "app_secret": acc.app_secret,
            "user_open_id": acc.user_open_id,
            "proxy_id": acc.proxy_id,
            "persona_id": acc.persona_id,
            "timezone": acc.timezone,
            "locale": acc.locale,
            "enabled": acc.enabled,
            "tier": acc.tier,
            "onboarded_at": acc.onboarded_at,
            "app_ref": acc.app_ref,
        }
        for key, value in patch.model_dump(exclude_unset=True).items():
            if value is not None:
                data[key] = value
        data["region"] = _as_region(data["region"])
        if data["proxy_id"] and data["proxy_id"] not in self.proxies:
            raise NotFound(f"代理「{data['proxy_id']}」不存在")

        updated = AccountSpec(**data)  # type: ignore[arg-type]
        self.accounts[account_id] = updated
        self._persist_accounts()
        self.logbus.emit(f"更新账号 {account_id}", account_id=account_id)
        return self._account_out(updated)

    def toggle_account(self, account_id: str, enabled: bool) -> AccountOut:
        acc = self.accounts.get(account_id)
        if acc is None:
            raise NotFound(f"账号「{account_id}」不存在")
        updated = replace(acc, enabled=enabled)
        self.accounts[account_id] = updated
        st = self.statuses.setdefault(account_id, RuntimeStatus())
        st.status = "online" if enabled else "offline"
        st.reason = "" if enabled else "已停用"
        st.since = datetime.now(timezone.utc).isoformat()
        self._persist_accounts()
        self.logbus.emit(
            f"账号 {account_id} 已{'启用' if enabled else '停用'}", account_id=account_id
        )
        return self._account_out(updated)

    def delete_account(self, account_id: str) -> str:
        acc = self.accounts.pop(account_id, None)
        if acc is None:
            raise NotFound(f"账号「{account_id}」不存在")
        self.statuses.pop(account_id, None)
        self._persist_accounts()
        self._archive_profile(account_id)
        self.logbus.emit(f"删除账号 {account_id}（profile 已归档）", account_id=account_id)
        return account_id

    def _archive_profile(self, account_id: str) -> None:
        src = self.config_manager.get_profile_paths(account_id).root_dir
        if not src.exists():
            return
        archive = self.config_manager.profiles_dir / "_archived"
        archive.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        shutil.move(str(src), str(archive / f"account_{account_id}-{stamp}"))

    # ── 代理 ────────────────────────────────────────────────────────────────
    def list_proxies(self) -> list[ProxyOut]:
        return [self._proxy_out(p) for p in self.proxies.values()]

    def _proxy_out(self, p: ProxySpec) -> ProxyOut:
        probe = self.probes.get(p.proxy_id)
        return ProxyOut(
            proxy_id=p.proxy_id,
            scheme=p.scheme,
            host=p.host,
            port=p.port,
            username=p.username,
            password=p.password,
            sticky_session_id=p.sticky_session_id,
            region=p.region.value,  # type: ignore[arg-type]
            country_code=p.country_code,
            bound_accounts=[
                a.account_id for a in self.accounts.values() if a.proxy_id == p.proxy_id
            ],
            last_checked_at=probe.checked_at if probe else None,
            last_check_ok=probe.ok if probe else None,
            last_check_latency_ms=probe.latency_ms if probe else None,
        )

    def create_proxy(self, payload: ProxyIn) -> ProxyOut:
        if payload.proxy_id in self.proxies:
            raise Conflict(f"代理 ID「{payload.proxy_id}」已存在")
        proxy = ProxySpec(
            proxy_id=payload.proxy_id,
            scheme=payload.scheme,
            host=payload.host,
            port=payload.port,
            username=payload.username,
            password=payload.password,
            sticky_session_id=payload.sticky_session_id,
            region=_as_region(payload.region),
            country_code=payload.country_code,
        )
        self.proxies[proxy.proxy_id] = proxy
        self._persist_proxies()
        self.logbus.emit(f"新增代理 {proxy.proxy_id}")
        return self._proxy_out(proxy)

    def update_proxy(self, proxy_id: str, patch: ProxyPatch) -> ProxyOut:
        cur = self.proxies.get(proxy_id)
        if cur is None:
            raise NotFound(f"代理「{proxy_id}」不存在")
        data = {
            "proxy_id": cur.proxy_id,
            "scheme": cur.scheme,
            "host": cur.host,
            "port": cur.port,
            "username": cur.username,
            "password": cur.password,
            "sticky_session_id": cur.sticky_session_id,
            "region": cur.region,
            "country_code": cur.country_code,
        }
        for key, value in patch.model_dump(exclude_unset=True).items():
            if value is not None:
                data[key] = value
        data["region"] = _as_region(data["region"])
        updated = ProxySpec(**data)  # type: ignore[arg-type]
        self.proxies[proxy_id] = updated
        self._persist_proxies()
        self.logbus.emit(f"更新代理 {proxy_id}")
        return self._proxy_out(updated)

    def delete_proxy(self, proxy_id: str) -> str:
        if proxy_id not in self.proxies:
            raise NotFound(f"代理「{proxy_id}」不存在")
        bound = [a.account_id for a in self.accounts.values() if a.proxy_id == proxy_id]
        if bound:
            raise Conflict(f"代理「{proxy_id}」仍被 {len(bound)} 个账号绑定：{', '.join(bound)}")
        self.proxies.pop(proxy_id)
        self.probes.pop(proxy_id, None)
        self._persist_proxies()
        self.logbus.emit(f"删除代理 {proxy_id}")
        return proxy_id

    async def check_proxy(self, proxy_id: str) -> ProxyOut:
        proxy = self.proxies.get(proxy_id)
        if proxy is None:
            raise NotFound(f"代理「{proxy_id}」不存在")
        started = time.perf_counter()
        ok = False
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(proxy.host, proxy.port), timeout=5.0
            )
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            _ = reader
            ok = True
        except (OSError, asyncio.TimeoutError):
            ok = False
        latency = int((time.perf_counter() - started) * 1000)
        self.probes[proxy_id] = ProxyProbe(
            ok=ok,
            latency_ms=latency,
            checked_at=datetime.now(timezone.utc).isoformat(),
        )
        self.logbus.emit(
            f"代理 {proxy_id} 拨测{'通过' if ok else '失败'}（{latency}ms）",
            level="INFO" if ok else "WARN",
        )
        return self._proxy_out(proxy)

    # ── 人设 ────────────────────────────────────────────────────────────────
    def list_personas(self) -> list[PersonaOut]:
        return [self._persona_out(p) for p in self.personas.values()]

    def _persona_out(self, p: PersonaSpec) -> PersonaOut:
        return PersonaOut(
            persona_id=p.persona_id,
            display_name=p.display_name,
            agents_md=p.agents_md,
            active_start_hour=p.active_start_hour,
            active_end_hour=p.active_end_hour,
            min_delay_sec=p.min_delay_sec,
            max_delay_sec=p.max_delay_sec,
            reply_probability=p.reply_probability,
            rate_limit=RateLimitOut(
                per_minute_max=p.rate_limit.per_minute_max,
                per_hour_max=p.rate_limit.per_hour_max,
                per_day_max=p.rate_limit.per_day_max,
                chat_cooldown_sec=p.rate_limit.chat_cooldown_sec,
                circuit_breaker_failures=p.rate_limit.circuit_breaker_failures,
                circuit_breaker_cooldown_sec=p.rate_limit.circuit_breaker_cooldown_sec,
            ),
            in_use_by=[
                a.account_id for a in self.accounts.values() if a.persona_id == p.persona_id
            ],
        )

    def create_persona(self, payload: PersonaIn) -> PersonaOut:
        if payload.persona_id in self.personas:
            raise Conflict(f"人设「{payload.persona_id}」已存在")
        rl = payload.rate_limit or RateLimitOut()
        persona = PersonaSpec(
            persona_id=payload.persona_id,
            display_name=payload.display_name or payload.persona_id,
            agents_md=payload.agents_md,
            active_start_hour=payload.active_start_hour,
            active_end_hour=payload.active_end_hour,
            min_delay_sec=payload.min_delay_sec,
            max_delay_sec=payload.max_delay_sec,
            reply_probability=payload.reply_probability,
            rate_limit=RateLimitPolicy(**rl.model_dump()),
        )
        self.personas[persona.persona_id] = persona
        self.store.save_persona(persona)
        self.logbus.emit(f"新增人设 {persona.display_name}")
        return self._persona_out(persona)

    def update_persona(self, persona_id: str, patch: PersonaPatch) -> PersonaOut:
        cur = self.personas.get(persona_id)
        if cur is None:
            raise NotFound(f"人设「{persona_id}」不存在")
        data = patch.model_dump(exclude_unset=True)
        rl = data.pop("rate_limit", None)
        rate_limit = (
            RateLimitPolicy(**{**cur.rate_limit.__dict__, **rl})
            if rl
            else cur.rate_limit
        )
        updated = PersonaSpec(
            persona_id=cur.persona_id,
            display_name=data.get("display_name", cur.display_name),
            agents_md=data.get("agents_md", cur.agents_md),
            active_start_hour=data.get("active_start_hour", cur.active_start_hour),
            active_end_hour=data.get("active_end_hour", cur.active_end_hour),
            min_delay_sec=data.get("min_delay_sec", cur.min_delay_sec),
            max_delay_sec=data.get("max_delay_sec", cur.max_delay_sec),
            reply_probability=data.get("reply_probability", cur.reply_probability),
            rate_limit=rate_limit,
        )
        self.personas[persona_id] = updated
        self.store.save_persona(updated)
        self.logbus.emit(f"更新人设 {updated.display_name}")
        return self._persona_out(updated)

    def delete_persona(self, persona_id: str) -> str:
        if persona_id not in self.personas:
            raise NotFound(f"人设「{persona_id}」不存在")
        in_use = [a.account_id for a in self.accounts.values() if a.persona_id == persona_id]
        if in_use:
            raise Conflict(f"人设「{persona_id}」仍被 {len(in_use)} 个账号使用：{', '.join(in_use)}")
        self.personas.pop(persona_id)
        self.store.delete_persona(persona_id)
        self.logbus.emit(f"删除人设 {persona_id}")
        return persona_id

    # ── 指标 ────────────────────────────────────────────────────────────────
    def stats(self) -> DashboardStats:
        sent, blocked = self.counters.today()
        online = sum(1 for s in self.statuses.values() if s.status == "online")
        return DashboardStats(
            online_accounts=online,
            total_accounts=len(self.accounts),
            messages_sent_today=sent,
            blocked_today=blocked,
            active_sessions=sum(self._session_count(a) for a in self.accounts),
        )

    def uptime(self) -> float:
        return time.monotonic() - self.started_at

    # ── 私有 ────────────────────────────────────────────────────────────────
    def _persist_accounts(self) -> None:
        self.store.save_accounts(list(self.accounts.values()))

    def _persist_proxies(self) -> None:
        self.store.save_proxies(list(self.proxies.values()))


def _as_region(value) -> Region:
    if isinstance(value, Region):
        return value
    return Region(str(value).lower())


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return value[0] + "***"
    return f"{value[:6]}***{value[-3:]}"
