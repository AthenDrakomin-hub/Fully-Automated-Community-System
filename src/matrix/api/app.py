"""FastAPI 控制面：账号 / 代理 / 人设 CRUD、指标、日志流。"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from matrix.api.logbus import LogBus
from matrix.api.runtime import Conflict, MatrixRuntime, NotFound
from matrix.api.schemas import (
    AccountIn,
    AccountOut,
    AccountPatch,
    DashboardStats,
    DeletedOut,
    HealthOut,
    LogEntry,
    PersonaIn,
    PersonaOut,
    PersonaPatch,
    ProxyIn,
    ProxyOut,
    ProxyPatch,
    ToggleIn,
)
from matrix.api.storage import ConfigStore, CounterStore
from matrix.infra.config_manager import ConfigManager

logger = logging.getLogger(__name__)


def build_runtime(workspace_root: Path) -> tuple[MatrixRuntime, LogBus]:
    """按工作区根目录装配运行时（config/ profiles/ data/ 都相对于它）。"""
    config_manager = ConfigManager(workspace_root=workspace_root)
    store = ConfigStore(config_manager.config_dir)
    counters = CounterStore(workspace_root / "data" / "matrix.db")
    logbus = LogBus()
    logbus.install_loguru()
    runtime = MatrixRuntime(
        config_manager=config_manager,
        store=store,
        counters=counters,
        logbus=logbus,
    )
    return runtime, logbus


def create_app(workspace_root: Path, static_dir: Path | None = None) -> FastAPI:
    runtime, logbus = build_runtime(workspace_root)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logbus.bind_loop(asyncio.get_running_loop())
        logbus.emit(f"控制面启动：{len(runtime.accounts)} 个账号 / {len(runtime.proxies)} 个代理")
        yield
        runtime.counters.close()

    app = FastAPI(title="Lark Matrix Console API", version=runtime.VERSION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://localhost:5199", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_rt() -> MatrixRuntime:
        return runtime

    @app.exception_handler(NotFound)
    async def _not_found(_request, exc: NotFound):
        return _json_error(404, str(exc))

    @app.exception_handler(Conflict)
    async def _conflict(_request, exc: Conflict):
        return _json_error(409, str(exc))

    # ── 指标 ────────────────────────────────────────────────────────────────
    @app.get("/api/stats", response_model=DashboardStats)
    async def stats(rt: MatrixRuntime = Depends(get_rt)) -> DashboardStats:
        return rt.stats()

    @app.get("/api/health", response_model=HealthOut)
    async def health(rt: MatrixRuntime = Depends(get_rt)) -> HealthOut:
        return HealthOut(
            ok=True,
            version=rt.VERSION,
            uptime_sec=round(rt.uptime(), 1),
            accounts=len(rt.accounts),
            active_sessions=rt.stats().active_sessions,
        )

    # ── 账号 ────────────────────────────────────────────────────────────────
    @app.get("/api/accounts", response_model=list[AccountOut])
    async def list_accounts(rt: MatrixRuntime = Depends(get_rt)) -> list[AccountOut]:
        return rt.list_accounts()

    @app.post("/api/accounts", response_model=AccountOut, status_code=201)
    async def create_account(payload: AccountIn, rt: MatrixRuntime = Depends(get_rt)) -> AccountOut:
        return rt.create_account(payload)

    @app.patch("/api/accounts/{account_id}", response_model=AccountOut)
    async def update_account(
        account_id: str, patch: AccountPatch, rt: MatrixRuntime = Depends(get_rt)
    ) -> AccountOut:
        return rt.update_account(account_id, patch)

    @app.patch("/api/accounts/{account_id}/toggle", response_model=AccountOut)
    async def toggle_account(
        account_id: str, payload: ToggleIn, rt: MatrixRuntime = Depends(get_rt)
    ) -> AccountOut:
        return rt.toggle_account(account_id, payload.enabled)

    @app.delete("/api/accounts/{account_id}", response_model=DeletedOut)
    async def delete_account(account_id: str, rt: MatrixRuntime = Depends(get_rt)) -> DeletedOut:
        return DeletedOut(deleted=rt.delete_account(account_id))

    # ── 代理 ────────────────────────────────────────────────────────────────
    @app.get("/api/proxies", response_model=list[ProxyOut])
    async def list_proxies(rt: MatrixRuntime = Depends(get_rt)) -> list[ProxyOut]:
        return rt.list_proxies()

    @app.post("/api/proxies", response_model=ProxyOut, status_code=201)
    async def create_proxy(payload: ProxyIn, rt: MatrixRuntime = Depends(get_rt)) -> ProxyOut:
        return rt.create_proxy(payload)

    @app.patch("/api/proxies/{proxy_id}", response_model=ProxyOut)
    async def update_proxy(
        proxy_id: str, patch: ProxyPatch, rt: MatrixRuntime = Depends(get_rt)
    ) -> ProxyOut:
        return rt.update_proxy(proxy_id, patch)

    @app.delete("/api/proxies/{proxy_id}", response_model=DeletedOut)
    async def delete_proxy(proxy_id: str, rt: MatrixRuntime = Depends(get_rt)) -> DeletedOut:
        return DeletedOut(deleted=rt.delete_proxy(proxy_id))

    @app.post("/api/proxies/{proxy_id}/check", response_model=ProxyOut)
    async def check_proxy(proxy_id: str, rt: MatrixRuntime = Depends(get_rt)) -> ProxyOut:
        return await rt.check_proxy(proxy_id)

    # ── 人设 ────────────────────────────────────────────────────────────────
    @app.get("/api/personas", response_model=list[PersonaOut])
    async def list_personas(rt: MatrixRuntime = Depends(get_rt)) -> list[PersonaOut]:
        return rt.list_personas()

    @app.post("/api/personas", response_model=PersonaOut, status_code=201)
    async def create_persona(payload: PersonaIn, rt: MatrixRuntime = Depends(get_rt)) -> PersonaOut:
        return rt.create_persona(payload)

    @app.patch("/api/personas/{persona_id}", response_model=PersonaOut)
    async def update_persona(
        persona_id: str, patch: PersonaPatch, rt: MatrixRuntime = Depends(get_rt)
    ) -> PersonaOut:
        return rt.update_persona(persona_id, patch)

    @app.delete("/api/personas/{persona_id}", response_model=DeletedOut)
    async def delete_persona(persona_id: str, rt: MatrixRuntime = Depends(get_rt)) -> DeletedOut:
        return DeletedOut(deleted=rt.delete_persona(persona_id))

    # ── 日志 ────────────────────────────────────────────────────────────────
    @app.get("/api/logs", response_model=list[LogEntry])
    async def list_logs(limit: int = 200) -> list[LogEntry]:
        return logbus.recent(max(1, min(limit, 1000)))

    # ── 投放与回流 ──────────────────────────────────────────────────────────
    @app.get("/api/cast")
    async def list_casts(date_str: str | None = None) -> dict:
        """当天所有投放单及状态计数。前端投放页读这个。"""
        from datetime import date as _date

        from matrix.cast.store import CastStore

        day = date_str or _date.today().isoformat()
        store = CastStore(workspace_root / "data" / "matrix.db")
        try:
            rows = []
            for rec in store.casts_on(day):
                counts = store.count_by_status(rec.cast_id)
                rows.append(
                    {
                        "cast_id": rec.cast_id,
                        "account_id": rec.account_id,
                        "chat_id": rec.chat_id,
                        "chat_name": rec.chat_name,
                        "start_at": rec.start_at,
                        "interval_sec": rec.interval_sec,
                        "counts": counts,
                        "total": sum(counts.values()),
                    }
                )
            return {"date": day, "casts": rows}
        finally:
            store.close()

    @app.get("/api/reflux")
    async def reflux(date_str: str | None = None) -> dict:
        """发出量 vs 群内反应。"""
        from datetime import date as _date

        from matrix.reflux import RefluxStore

        day = date_str or _date.today().isoformat()
        store = RefluxStore(workspace_root / "data" / "matrix.db")
        try:
            report = store.report(day)
            return {
                "date": day,
                "rows": [
                    {
                        "chat_id": r.chat_id,
                        "sent": r.sent,
                        "inbound": r.inbound,
                        "responders": r.responders,
                        "reply_within": r.reply_within,
                        "hit_rate": round(r.hit_rate, 3),
                    }
                    for r in report.rows
                ],
                "totals": {
                    "sent": report.totals.sent,
                    "inbound": report.totals.inbound,
                    "reply_within": report.totals.reply_within,
                    "hit_rate": round(report.totals.hit_rate, 3),
                },
            }
        finally:
            store.close()


    @app.websocket("/ws/logs")
    async def ws_logs(ws: WebSocket) -> None:
        await ws.accept()
        queue = logbus.subscribe()
        try:
            for entry in reversed(logbus.recent(50)):
                await ws.send_text(entry.model_dump_json())
            while True:
                entry = await queue.get()
                await ws.send_text(entry.model_dump_json())
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        finally:
            logbus.unsubscribe(queue)

    # ── 静态资源（生产模式下托管前端构建产物） ──────────────────────────────
    if static_dir and static_dir.exists():
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith(("api", "ws")):
                raise HTTPException(404)
            target = static_dir / full_path
            if full_path and target.is_file():
                return FileResponse(target)
            return FileResponse(static_dir / "index.html")

    return app


def _json_error(status: int, message: str):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=status, content={"detail": message})
