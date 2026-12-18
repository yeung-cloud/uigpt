import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.agent.loop import AgentEngine
from veylo.agent.memory_pipeline import redact_secrets
from veylo.agent.runner import RunEventBroker
from veylo.api.automation_routes import create_automation_router
from veylo.api.identity import identity_router
from veylo.api.operations import operations_router
from veylo.api.studio_routes import create_studio_router
from veylo.core.config import Settings, get_settings
from veylo.core.production import production_store
from veylo.core.security import get_current_user
from veylo.core.storage import LocalObjectStorage, ObjectStorage
from veylo.domain.assets import AssetAccessDeniedError, AssetService
from veylo.domain.automations import AutomationScheduler, AutomationService
from veylo.domain.commerce import snapshot
from veylo.domain.database import create_all_tables, get_db, get_session_factory, init_engine
from veylo.domain.models import (
    AgentRun,
    ApprovalRequest,
    AssetVersion,
    Conversation,
    ConversationMessage,
    CreditLedger,
    RunEvent,
    SteerInput,
    ToolCallRecord,
    User,
    UserMemory,
    Usage,
)
from veylo.domain.recovery import close_run
from veylo.domain.schema import check_version
from veylo.mcp.client_adapter import load_user_mcp_handlers
from veylo.providers.llm import ModelUnavailableError, LLMProvider, MODEL_CATALOG, OpenAICompatibleGateway
from veylo.tools.base import ToolRouter
from veylo.tools.builtin import (
    ChartGenerateTool,
    DocumentGenerateTool,
    MathComputeTool,
    RealImageGenerateTool,
    SpreadsheetAnalyzeTool,
    WebSearchTool,
)


# ---- Pydantic Schemas ----

class CreateRunReq(BaseModel):
    source: Literal["personal", "platform"] | None = None
    goal: str = Field(min_length=1)
    conversation_id: str | None = None
    model_preference: str = "auto"
    attached_version_ids: list[str] = Field(default_factory=list)
    requires_vision: bool = False
    background: bool = True


class SteerReq(BaseModel):
    content: str = Field(min_length=1)


class ApprovalDecisionReq(BaseModel):
    decision: Literal["approved", "rejected"]
    approve_for_conversation: bool = False
    background: bool = False


class MemoryCreateReq(BaseModel):
    content: str = Field(min_length=1)


class MemoryUpdateReq(BaseModel):
    content: str = Field(min_length=1)


class MemoryToggleReq(BaseModel):
    enabled: bool


def build_default_router(settings: Settings) -> ToolRouter:
    """Register ONLY real, executable tools — zero stub/placeholder tools in production router."""
    router = ToolRouter()
    router.register(SpreadsheetAnalyzeTool())
    router.register(MathComputeTool())
    router.register(ChartGenerateTool())
    router.register(DocumentGenerateTool())
    if not settings.commercial:
        router.register(WebSearchTool(settings))
        router.register(RealImageGenerateTool(settings))
    return router


def create_app(
    *,
    settings: Settings | None = None,
    llm_provider: LLMProvider | None = None,
    storage: ObjectStorage | None = None,
    enable_automation_scheduler: bool = False,
) -> FastAPI:
    cfg = settings or get_settings()
    if cfg.env != "development" and (
        cfg.jwt_secret.startswith("dev-insecure") or len(cfg.jwt_secret) < 32
    ):
        raise RuntimeError("非开发环境禁止使用默认或过短的 VEYLO_JWT_SECRET（须 >= 32 字符）")
    if cfg.env != "development":
        obj_storage = production_store(cfg)
    else:
        obj_storage = storage or LocalObjectStorage(cfg.storage_local_dir)
    historical = {}
    if cfg.env != "development" and cfg.historical_local_dir:
        from pathlib import Path
        legacy = Path(cfg.historical_local_dir)
        if not legacy.is_absolute() or not legacy.is_dir():
            raise RuntimeError("历史只读目录未挂载")
        historical["local"] = LocalObjectStorage(legacy)
    asset_service = AssetService(obj_storage, cfg, historical=historical)
    llm = llm_provider or OpenAICompatibleGateway(cfg)
    router = build_default_router(cfg)
    broker = RunEventBroker()
    engine = AgentEngine(
        settings=cfg, llm=llm, router=router, asset_service=asset_service, broker=broker
    )
    automation_service = AutomationService(asset_service, engine)
    automation_scheduler = AutomationScheduler(automation_service, get_session_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db_engine = init_engine(cfg.database_url)
        lock = None
        started = False
        try:
            if cfg.env == "development":
                await create_all_tables(db_engine)
            else:
                await check_version(db_engine)
                if enable_automation_scheduler:
                    lock = await db_engine.connect()
                    if not await lock.scalar(text("SELECT pg_try_advisory_lock(2026121801)")):
                        raise RuntimeError("该数据库已有调度实例")
                    await lock.commit()
            if enable_automation_scheduler:
                automation_scheduler.start()
                started = True
            yield
        finally:
            if started:
                await automation_scheduler.stop()
            if lock:
                await lock.close()
            await db_engine.dispose()

    app = FastAPI(
        title="Veylo API",
        version="0.2.0",
        description="Veylo Universal AI Agent Platform Backend",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[] if cfg.env != "development" else [
            "http://localhost:5175",
            "http://127.0.0.1:5175",
            "http://localhost:4175",
            "http://127.0.0.1:4175",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = cfg
    app.include_router(identity_router(cfg))
    if cfg.commercial:
        app.include_router(operations_router(cfg))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"detail": "请求参数不合法，请检查输入"}, status_code=422)

    @app.exception_handler(ModelUnavailableError)
    async def unavailable(request, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(IntegrityError)
    async def duplicate(request, error):
        return JSONResponse({"detail": "记录已存在或请求冲突"}, status_code=409)

    app.state.agent_engine = engine
    app.state.asset_service = asset_service
    app.state.tool_router = router
    app.state.event_broker = broker
    app.state.automation_scheduler = automation_scheduler
    app.state.automation_scheduler_enabled = enable_automation_scheduler
    studio_router = create_studio_router(asset_service)
    if cfg.commercial:
        @app.post("/api/v1/mcp/servers")
        async def block_custom():
            raise HTTPException(403, "公开模式仅允许平台工具")

        studio_router.routes[:] = [route for route in studio_router.routes
                                   if "/mcp/" not in route.path or "GET" in route.methods]
    app.include_router(studio_router)
    app.include_router(create_automation_router(asset_service, engine))

    async def execute(db, run, **kwargs):
        if not cfg.commercial:
            return await engine.execute_run(db, run, **kwargs)
        uid, rid = run.user_id, run.id
        try:
            return await engine.execute_run(db, run, **kwargs)
        except (Exception, asyncio.CancelledError) as exc:
            await db.rollback()
            await close_run(db, uid, rid, "任务中断，请核对资料和用量")
            await db.commit()
            await broker.notify(rid)
            if isinstance(exc, asyncio.CancelledError):
                raise
            await db.refresh(run)
            return run

    async def _run_in_background(
        run_id: str,
        user_id: str,
        *,
        attached_version_ids: list[str] | None = None,
        requires_vision: bool = False,
        resumed_messages: list[dict[str, Any]] | None = None,
        approved_tool_call_id: str | None = None,
        rejected_tool_call_id: str | None = None,
        private_data_approved_for_run: bool = False,
        has_private_data: bool = False,
        saved_outbound_revocation_gen: int | None = None,
    ) -> None:
        factory = get_session_factory()
        async with factory() as bg_db:
            res = await bg_db.execute(select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id))
            bg_run = res.scalar_one_or_none()
            if bg_run is None:
                return
            extra_handlers = [] if cfg.commercial else await load_user_mcp_handlers(bg_db, user_id=user_id)
            await execute(
                bg_db,
                bg_run,
                attached_version_ids=attached_version_ids,
                requires_vision=requires_vision,
                resumed_messages=resumed_messages,
                approved_tool_call_id=approved_tool_call_id,
                rejected_tool_call_id=rejected_tool_call_id,
                private_data_approved_for_run=private_data_approved_for_run,
                has_private_data=has_private_data,
                saved_outbound_revocation_gen=saved_outbound_revocation_gen,
                extra_handlers=extra_handlers,
            )

    @app.get("/api/v1/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "veylo-api",
            "openai_configured": bool(cfg.openai_api_key),
            "dashscope_configured": bool(cfg.dashscope_api_key),
            "apiyi_configured": bool(cfg.apiyi_api_key),
            "default_model": cfg.default_model,
            "search_provider": cfg.search_provider,
            "storage_provider": obj_storage.provider_name,
        }

    async def list_models() -> list[dict[str, Any]]:
        has_any = bool(cfg.openai_api_key or cfg.dashscope_api_key or cfg.apiyi_api_key)
        items: list[dict[str, Any]] = [
            {
                "id": "auto",
                "label": "智能调度 (Auto)",
                "provider": "Veylo Router",
                "supports_vision": True,
                "available": has_any,
                "unavailable_reason": None if has_any else "未配置任何模型 API Key（请配置 OPENAI_API_KEY）",
            }
        ]
        for cap in MODEL_CATALOG.values():
            configured = (
                (cap.provider == "openai" and bool(cfg.openai_api_key))
                or (cap.provider == "dashscope" and bool(cfg.dashscope_api_key))
                or (cap.provider == "apiyi" and bool(cfg.apiyi_api_key))
            )
            items.append(
                {
                    "id": cap.model_id,
                    "label": cap.model_id,
                    "provider": cap.provider,
                    "supports_vision": cap.supports_vision,
                    "available": configured,
                    "unavailable_reason": None if configured else f"未配置 {cap.provider.upper()} API Key",
                }
            )
        return items

    if not cfg.commercial:
        app.get("/api/v1/models")(list_models)

    @app.patch("/api/v1/me/memory-toggle")
    async def toggle_memory(
        req: MemoryToggleReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        user.memory_enabled = req.enabled
        await db.commit()
        return {"memory_enabled": user.memory_enabled}

    # ---- Conversations ----

    @app.get("/api/v1/conversations")
    async def list_conversations(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(Conversation)
                .where(Conversation.user_id == user.id)
                .order_by(Conversation.updated_at.desc())
            )
        ).scalars().all()
        return [
            {
                "id": c.id,
                "title": c.title,
                "private_data_approved": c.private_data_approved,
                "updated_at": c.updated_at.isoformat() if c.updated_at else "",
            }
            for c in rows
        ]

    @app.get("/api/v1/conversations/{conversation_id}/messages")
    async def list_conversation_messages(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        conv_res = await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user.id
            )
        )
        if conv_res.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在或无权访问")

        rows = (
            await db.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.user_id == user.id,
                )
                .order_by(ConversationMessage.created_at.asc())
            )
        ).scalars().all()
        return [
            {
                "id": m.id,
                "run_id": m.run_id,
                "role": m.role,
                "content": m.content,
                "tool_call_id": m.tool_call_id,
                "attached_version_ids": m.attached_version_ids,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ]

    @app.delete("/api/v1/conversations/{conversation_id}")
    async def delete_conversation(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        conv_res = await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user.id
            )
        )
        conv = conv_res.scalar_one_or_none()
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在或无权访问")
        await db.delete(conv)
        await db.commit()
        return {"deleted": True, "id": conversation_id}

    @app.get("/api/v1/conversations/{conversation_id}/active-run")
    async def get_conversation_active_run(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        """Read-only endpoint returning the current active (queued/running/waiting_approval) run for refresh resume."""
        conv_res = await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user.id
            )
        )
        if conv_res.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在或无权访问")

        active_res = await db.execute(
            select(AgentRun)
            .where(
                AgentRun.conversation_id == conversation_id,
                AgentRun.user_id == user.id,
                AgentRun.status.in_(("queued", "running", "waiting_approval")),
            )
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        )
        active_run = active_res.scalar_one_or_none()
        if active_run is None:
            return {
                "conversation_id": conversation_id,
                "has_active_run": False,
                "run": None,
                "pending_approvals": [],
            }
        serialized = await _serialize_run(db, active_run)
        pending_approvals = [a for a in serialized["approvals"] if a["status"] == "pending"]
        return {
            "conversation_id": conversation_id,
            "has_active_run": True,
            "run": serialized,
            "pending_approvals": pending_approvals,
        }

    @app.post("/api/v1/conversations/{conversation_id}/revoke-outbound")
    async def revoke_conversation_outbound(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        conv_res = await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user.id
            )
        )
        conv = conv_res.scalar_one_or_none()
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在或无权访问")
        conv.private_data_approved = False
        await db.commit()
        engine.mark_outbound_revoked(conv.id)
        return {"conversation_id": conv.id, "private_data_approved": False}

    # ---- Assets ----

    @app.post("/api/v1/assets/upload")
    async def upload_asset(
        file: UploadFile = File(...),
        kind: str = Query(default="document"),
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        if cfg.commercial:
            limit = (await snapshot(db, cfg))["max_upload_mb"] * 1048576
            raw = await file.read(limit + 1)
            if len(raw) > limit:
                raise HTTPException(413, "文件过大")
        else:
            raw = await file.read()
        asset, ver = await asset_service.create_asset(
            db,
            user_id=user.id,
            name=file.filename or "untitled",
            kind=kind,
            mime_type=file.content_type or "application/octet-stream",
            data=raw,
            source="upload",
            summary="用户上传原件",
        )
        await db.commit()
        return {
            "asset_id": asset.id,
            "version_id": ver.id,
            "name": asset.name,
            "kind": asset.kind,
            "size_bytes": ver.size_bytes,
        }

    @app.get("/api/v1/assets")
    async def list_assets(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = await asset_service.list_assets(db, user_id=user.id)
        return [
            {
                "id": a.id,
                "name": a.name,
                "kind": a.kind,
                "mime_type": a.mime_type,
                "selected_version_id": a.selected_version_id,
            }
            for a in rows
        ]

    @app.get("/api/v1/assets/{asset_id}/versions")
    async def list_asset_versions(
        asset_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            await asset_service.get_asset(db, user_id=user.id, asset_id=asset_id)
        except AssetAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        res = await db.execute(
            select(AssetVersion)
            .where(AssetVersion.asset_id == asset_id, AssetVersion.user_id == user.id)
            .order_by(AssetVersion.version_number.asc())
        )
        return [
            {
                "id": v.id,
                "version_number": v.version_number,
                "parent_version_id": v.parent_version_id,
                "size_bytes": v.size_bytes,
                "source": v.source,
                "summary": v.summary,
            }
            for v in res.scalars().all()
        ]

    @app.get("/api/v1/assets/versions/{version_id}/download")
    async def download_asset_version(
        version_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> Response:
        try:
            asset, _ver, data = await asset_service.get_version_bytes(
                db, user_id=user.id, version_id=version_id
            )
        except AssetAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        encoded_name = quote(asset.name, safe="")
        return Response(
            content=data,
            media_type=asset.mime_type,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
        )

    # ---- Agent Runs & Real-time SSE ----

    async def _serialize_run(db: AsyncSession, run: AgentRun) -> dict[str, Any]:
        ev_res = await db.execute(
            select(RunEvent).where(RunEvent.run_id == run.id).order_by(RunEvent.seq.asc())
        )
        tc_res = await db.execute(
            select(ToolCallRecord)
            .where(ToolCallRecord.run_id == run.id)
            .order_by(ToolCallRecord.created_at.asc())
        )
        appr_res = await db.execute(
            select(ApprovalRequest)
            .where(ApprovalRequest.run_id == run.id)
            .order_by(ApprovalRequest.created_at.asc())
        )
        return {
            "id": run.id,
            "source": run.source,
            "usage": [dict(model=u.model, source=u.source, state=u.state, amount=float(u.amount),
                           input_tokens=u.input_tokens, output_tokens=u.output_tokens)
                      for u in await db.scalars(select(Usage).where(Usage.run_id == run.id,
                          Usage.user_id == run.user_id).order_by(Usage.created_at))],
            "conversation_id": run.conversation_id,
            "goal": run.goal,
            "model_preference": run.model_preference,
            "resolved_model": run.resolved_model,
            "status": run.status,
            "final_output": run.final_output,
            "error_message": run.error_message,
            "memory_polluted": run.memory_polluted,
            "last_seq": run.last_seq,
            "events": [
                {
                    "seq": e.seq,
                    "type": e.event_type,
                    "payload": {
                        k: v for k, v in (e.payload or {}).items() if k != "messages_snapshot"
                    },
                }
                for e in ev_res.scalars().all()
            ],
            "tool_calls": [
                {
                    "id": tc.id,
                    "call_id": tc.call_id,
                    "tool_name": tc.tool_name,
                    "status": tc.status,
                    "result_summary": tc.result_summary,
                    "is_external_context": tc.is_external_context,
                }
                for tc in tc_res.scalars().all()
            ],
            "approvals": [
                {
                    "id": a.id,
                    "approval_type": a.approval_type,
                    "tool_call_id": a.tool_call_id,
                    "tool_name": a.tool_name,
                    "receiver": a.receiver,
                    "estimated_credits": float(a.estimated_credits),
                    "involved_assets": a.involved_assets,
                    "status": a.status,
                    "reason": a.reason,
                }
                for a in appr_res.scalars().all()
            ],
        }

    @app.post("/api/v1/runs")
    async def create_run(
        req: CreateRunReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        ids = req.attached_version_ids
        if cfg.commercial and ids:
            if len(ids) > 12 or len(set(ids)) != len(ids):
                raise HTTPException(422, "每次最多附加 12 个不同的文件版本")
            sizes = list(await db.scalars(select(AssetVersion.size_bytes).where(
                AssetVersion.id.in_(ids), AssetVersion.user_id == user.id)))
            if len(sizes) != len(ids):
                raise HTTPException(403, "附件不存在或无权访问")
            if sum(sizes) > 32 * 1048576:
                raise HTTPException(413, "附件总量不得超过 32 MB")
        else:
            for vid in req.attached_version_ids:
                try:
                    await asset_service.get_version_bytes(db, user_id=user.id, version_id=vid)
                except AssetAccessDeniedError as exc:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

        conv_id = req.conversation_id
        if conv_id:
            conv_res = await db.execute(
                select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user.id)
            )
            if conv_res.scalar_one_or_none() is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在或无权访问")
        else:
            conv = Conversation(user_id=user.id, title=req.goal[:40])
            db.add(conv)
            await db.flush()
            conv_id = conv.id

        run = AgentRun(
            conversation_id=conv_id,
            user_id=user.id,
            goal=req.goal,
            tariff=await snapshot(db, cfg) if cfg.commercial else {},
            source=req.source or user.source,
            model_preference=req.model_preference,
            status="queued",
        )
        db.add(run)
        await db.commit()

        if req.background:
            task = asyncio.create_task(
                _run_in_background(
                    run.id,
                    user.id,
                    attached_version_ids=req.attached_version_ids,
                    requires_vision=req.requires_vision,
                )
            )
            broker.register_task(run.id, task)
            return await _serialize_run(db, run)

        extra_handlers = [] if cfg.commercial else await load_user_mcp_handlers(db, user_id=user.id)
        await execute(
            db,
            run,
            attached_version_ids=req.attached_version_ids,
            requires_vision=req.requires_vision,
            extra_handlers=extra_handlers,
        )
        return await _serialize_run(db, run)

    @app.get("/api/v1/runs/{run_id}")
    async def get_run(
        run_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None or run.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="运行记录不存在或无权访问")
        return await _serialize_run(db, run)

    @app.get("/api/v1/runs/{run_id}/events")
    async def stream_run_events(
        run_id: str,
        after_seq: int = Query(default=0, ge=0),
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> StreamingResponse:
        res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None or run.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="运行记录不存在或无权访问")

        return StreamingResponse(
            broker.stream_events(get_session_factory(), run_id=run_id, after_seq=after_seq),
            media_type="text/event-stream",
        )

    @app.post("/api/v1/runs/{run_id}/steer")
    async def steer_run(
        run_id: str,
        req: SteerReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None or run.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="运行记录不存在或无权访问")
        steer = SteerInput(run_id=run_id, user_id=user.id, content=req.content, consumed=False)
        db.add(steer)
        await db.commit()
        return {"steer_id": steer.id, "run_id": run_id, "status": "queued"}

    @app.post("/api/v1/runs/{run_id}/cancel")
    async def cancel_run(
        run_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None or run.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="运行记录不存在或无权访问")
        engine.request_cancel(run_id)
        now_utc = datetime.now(timezone.utc)
        upd = await db.execute(
            update(AgentRun)
            .where(
                AgentRun.id == run_id,
                AgentRun.user_id == user.id,
                AgentRun.status.notin_(("completed", "failed", "cancelled")),
            )
            .values(status="cancelled")
        )
        if upd.rowcount == 1 or run.status == "cancelled":
            await db.execute(
                update(ApprovalRequest)
                .where(
                    ApprovalRequest.run_id == run_id,
                    ApprovalRequest.user_id == user.id,
                    ApprovalRequest.status == "pending",
                )
                .values(status="cancelled", decided_at=now_utc)
            )
            await db.execute(
                update(ToolCallRecord)
                .where(
                    ToolCallRecord.run_id == run_id,
                    ToolCallRecord.user_id == user.id,
                    ToolCallRecord.status == "waiting_approval",
                )
                .values(status="cancelled", result_summary="任务已取消，待审批调用已关闭。")
            )
        await db.commit()
        await db.refresh(run)
        await broker.notify(run_id)
        return {"run_id": run_id, "status": run.status}

    @app.post("/api/v1/approvals/{approval_id}/decision")
    async def decide_approval(
        approval_id: str,
        req: ApprovalDecisionReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
        appr = res.scalar_one_or_none()
        if appr is None or appr.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="审批记录不存在或无权访问")

        run_res = await db.execute(
            select(AgentRun).where(AgentRun.id == appr.run_id, AgentRun.user_id == user.id)
        )
        run = run_res.scalar_one_or_none()
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联运行记录不存在或无权访问")

        if cfg.commercial and (run.tariff or {}).get("automation_id"):
            raise HTTPException(409, "定时任务禁止恢复交互式审批")
        now_utc = datetime.now(timezone.utc)
        appr_upd = await db.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval_id,
                ApprovalRequest.user_id == user.id,
                ApprovalRequest.status == "pending",
            )
            .values(status=req.decision, decided_at=now_utc)
        )
        if appr_upd.rowcount != 1:
            await db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该审批已处理")

        if appr.approval_type == "private_data_outbound" and req.decision == "rejected":
            run_values: dict[str, Any] = {
                "status": "cancelled",
                "error_message": "已拒绝外发并停止后续调用，已发生的用量请查看明细。",
            }
        else:
            run_values = {"status": "queued"}

        run_upd = await db.execute(
            update(AgentRun)
            .where(
                AgentRun.id == run.id,
                AgentRun.user_id == user.id,
                AgentRun.status == "waiting_approval",
            )
            .values(**run_values)
        )
        if run_upd.rowcount != 1:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="任务当前不处于待审批状态，无法提交审批决定",
            )

        ev_res = await db.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run.id, RunEvent.event_type == "approval.required")
            .order_by(RunEvent.seq.desc())
        )
        appr_ev = ev_res.scalars().first()
        ev_payload = appr_ev.payload if appr_ev else {}

        # P0-05: Private data outbound approval decision
        if appr.approval_type == "private_data_outbound":
            if req.decision == "rejected":
                await db.commit()
                await db.refresh(run)
                await broker.notify(run.id)
                return await _serialize_run(db, run)

            if req.approve_for_conversation:
                await db.execute(
                    update(Conversation)
                    .where(
                        Conversation.id == run.conversation_id,
                        Conversation.user_id == user.id,
                    )
                    .values(private_data_approved=True)
                )
            await db.commit()
            await db.refresh(run)

            attached_ids = ev_payload.get("attached_version_ids") or []
            req_vision = bool(ev_payload.get("requires_vision", False))
            snapshot = ev_payload.get("messages_snapshot")
            pending_approved_tc = ev_payload.get("pending_approved_tool_call_id")
            pending_rejected_tc = ev_payload.get("pending_rejected_tool_call_id")
            single_run_only = not req.approve_for_conversation

            if req.background:
                task = asyncio.create_task(
                    _run_in_background(
                        run.id,
                        user.id,
                        attached_version_ids=attached_ids,
                        requires_vision=req_vision,
                        resumed_messages=snapshot,
                        approved_tool_call_id=pending_approved_tc,
                        rejected_tool_call_id=pending_rejected_tc,
                        private_data_approved_for_run=single_run_only,
                        has_private_data=True,
                    )
                )
                broker.register_task(run.id, task)
                return await _serialize_run(db, run)

            extra_handlers = [] if cfg.commercial else await load_user_mcp_handlers(db, user_id=user.id)
            await execute(
                db,
                run,
                attached_version_ids=attached_ids,
                requires_vision=req_vision,
                resumed_messages=snapshot,
                approved_tool_call_id=pending_approved_tc,
                rejected_tool_call_id=pending_rejected_tc,
                private_data_approved_for_run=single_run_only,
                has_private_data=True,
                extra_handlers=extra_handlers,
            )
            return await _serialize_run(db, run)

        # Tool-call approval decision
        snapshot = ev_payload.get("messages_snapshot")
        req_vision = bool(ev_payload.get("requires_vision", False))
        has_private_data = bool(ev_payload.get("has_private_data", False))
        saved_priv_for_run = bool(ev_payload.get("private_data_approved_for_run", False))
        saved_rev_gen = ev_payload.get("outbound_revocation_gen")
        await db.commit()
        await db.refresh(run)
        if req.background:
            task = asyncio.create_task(
                _run_in_background(
                    run.id,
                    user.id,
                    requires_vision=req_vision,
                    resumed_messages=snapshot,
                    approved_tool_call_id=appr.tool_call_id if req.decision == "approved" else None,
                    rejected_tool_call_id=appr.tool_call_id if req.decision == "rejected" else None,
                    private_data_approved_for_run=saved_priv_for_run,
                    has_private_data=has_private_data,
                    saved_outbound_revocation_gen=saved_rev_gen,
                )
            )
            broker.register_task(run.id, task)
            return await _serialize_run(db, run)

        extra_handlers = [] if cfg.commercial else await load_user_mcp_handlers(db, user_id=user.id)
        await execute(
            db,
            run,
            requires_vision=req_vision,
            resumed_messages=snapshot,
            approved_tool_call_id=appr.tool_call_id if req.decision == "approved" else None,
            rejected_tool_call_id=appr.tool_call_id if req.decision == "rejected" else None,
            private_data_approved_for_run=saved_priv_for_run,
            has_private_data=has_private_data,
            saved_outbound_revocation_gen=saved_rev_gen,
            extra_handlers=extra_handlers,
        )
        return await _serialize_run(db, run)

    # ---- Memories & Credits ----

    @app.get("/api/v1/memories")
    async def list_memories(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        res = await db.execute(
            select(UserMemory)
            .where(UserMemory.user_id == user.id, UserMemory.is_active == True)  # noqa: E712
            .order_by(UserMemory.updated_at.desc())
        )
        return [
            {
                "id": m.id,
                "content": m.content,
                "source_run_id": m.source_run_id,
                "external_pollution_blocked": m.external_pollution_blocked,
            }
            for m in res.scalars().all()
        ]

    @app.post("/api/v1/memories")
    async def create_memory(
        req: MemoryCreateReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        mem = UserMemory(user_id=user.id, content=redact_secrets(req.content))
        db.add(mem)
        await db.commit()
        return {"id": mem.id, "content": mem.content}

    @app.patch("/api/v1/memories/{memory_id}")
    async def update_memory(
        memory_id: str,
        req: MemoryUpdateReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(UserMemory).where(UserMemory.id == memory_id))
        mem = res.scalar_one_or_none()
        if mem is None or mem.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记忆不存在或无权访问")
        mem.content = redact_secrets(req.content)
        await db.commit()
        return {"id": mem.id, "content": mem.content}

    @app.delete("/api/v1/memories/{memory_id}")
    async def delete_memory(
        memory_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        res = await db.execute(select(UserMemory).where(UserMemory.id == memory_id))
        mem = res.scalar_one_or_none()
        if mem is None or mem.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记忆不存在或无权访问")
        mem.is_active = False
        await db.commit()
        return {"deleted": True, "id": memory_id}

    @app.get("/api/v1/credits/ledger")
    async def list_ledger(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        res = await db.execute(
            select(CreditLedger)
            .where(CreditLedger.user_id == user.id)
            .order_by(CreditLedger.created_at.desc())
        )
        return [
            {
                "id": item.id,
                "idempotency_key": item.idempotency_key,
                "action": item.action,
                "amount": float(item.amount),
                "created_at": item.created_at,
                "state": item.state,
            }
            for item in res.scalars().all()
        ]

    return app


app = create_app(enable_automation_scheduler=True)
