import asyncio
import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.core import sandbox
from veylo.core.security import get_current_user
from veylo.domain.assets import AssetAccessDeniedError, AssetService
from veylo.domain.commerce import snapshot
from veylo.domain.database import get_db
from veylo.domain.mcp_registry import McpAccessDeniedError, McpRegistryService, McpRevokedError
from veylo.domain.metering import media
from veylo.domain.models import (
    CanvasEdge,
    CanvasNode,
    StudioCanvas,
    User,
    VideoProject,
    VideoShot,
    VideoShotCandidate,
)
from veylo.domain.studio import StudioAccessDeniedError, StudioService
from veylo.mcp.builtin_engines import run_real_sculta_eval
from veylo.mcp.client_adapter import discover_mcp_server_tools


class CreateCanvasReq(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AddSourceNodeReq(BaseModel):
    asset_id: str
    asset_version_id: str
    title: str
    x: int = 60
    y: int = 120


class MoveNodeReq(BaseModel):
    x: int
    y: int


class DeriveVariantReq(BaseModel):
    source_node_id: str
    title: str
    prompt: str
    node_type: Literal["variant", "edit"] = "variant"
    variant_base64: str = Field(default="")


class SendToVideoReq(BaseModel):
    project_id: str
    shot_id: str


class CreateVideoProjectReq(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    script_summary: str = ""
    shots: list[dict[str, Any]] = Field(default_factory=list)


class SelectShotVersionReq(BaseModel):
    asset_version_id: str


class ShotCallbackReq(BaseModel):
    request_seq: int = 1
    callback_idempotency_key: str = Field(min_length=1)
    media_base64: str = Field(min_length=16)
    source_note: str = "shot_generation_callback"


class RegenerateShotReq(BaseModel):
    new_prompt: str | None = None


class ScultaModelReq(BaseModel):
    name: str = Field(default="veylo_part", min_length=1)
    script: str = Field(
        default="body = box(40, 24, 16, z0=0) | bevel(vertical, 2, segs=2) | shell(2, open_top=true)",
        min_length=3,
    )
    unit: str = Field(default="mm")


class AddMcpServerReq(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    transport: str = Field(min_length=1, max_length=512)
    description: str = ""
    policy: Literal["auto", "prompt", "writes", "approve"] = "prompt"


class UpdateMcpPolicyReq(BaseModel):
    policy: Literal["auto", "prompt", "writes", "approve"]


def create_studio_router(asset_service: AssetService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["studio-mcp"])
    studio = StudioService(asset_service)
    cfg = asset_service.cfg
    public = bool(cfg and cfg.commercial)

    # ---- Image Infinite Canvas ----

    @router.get("/canvases")
    async def list_canvases(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(StudioCanvas)
                .where(StudioCanvas.user_id == user.id)
                .order_by(StudioCanvas.created_at.desc())
            )
        ).scalars().all()
        return [{"id": c.id, "title": c.title} for c in rows]

    @router.post("/canvases")
    async def create_canvas(
        req: CreateCanvasReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        canvas = await studio.create_canvas(db, user_id=user.id, title=req.title)
        await db.commit()
        return {"id": canvas.id, "title": canvas.title}

    @router.get("/canvases/{canvas_id}")
    async def get_canvas(
        canvas_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            canvas = await studio.get_canvas(db, user_id=user.id, canvas_id=canvas_id)
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        nodes = (
            await db.execute(select(CanvasNode).where(CanvasNode.canvas_id == canvas_id))
        ).scalars().all()
        edges = (
            await db.execute(select(CanvasEdge).where(CanvasEdge.canvas_id == canvas_id))
        ).scalars().all()
        return {
            "id": canvas.id,
            "title": canvas.title,
            "nodes": [
                {
                    "id": n.id,
                    "title": n.title,
                    "node_type": n.node_type,
                    "asset_id": n.asset_id,
                    "asset_version_id": n.asset_version_id,
                    "x": n.x,
                    "y": n.y,
                    "prompt": n.prompt,
                }
                for n in nodes
            ],
            "edges": [
                {
                    "id": e.id,
                    "from_node_id": e.from_node_id,
                    "to_node_id": e.to_node_id,
                    "label": e.label,
                }
                for e in edges
            ],
        }

    @router.post("/canvases/{canvas_id}/nodes")
    async def add_source_node(
        canvas_id: str,
        req: AddSourceNodeReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            node = await studio.add_source_node(
                db,
                user_id=user.id,
                canvas_id=canvas_id,
                asset_id=req.asset_id,
                asset_version_id=req.asset_version_id,
                title=req.title,
                x=req.x,
                y=req.y,
            )
            await db.commit()
        except (StudioAccessDeniedError, AssetAccessDeniedError) as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "id": node.id,
            "asset_id": node.asset_id,
            "asset_version_id": node.asset_version_id,
            "title": node.title,
            "x": node.x,
            "y": node.y,
        }

    @router.patch("/canvases/{canvas_id}/nodes/{node_id}")
    async def move_canvas_node(
        canvas_id: str,
        node_id: str,
        req: MoveNodeReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        node_res = await db.execute(
            select(CanvasNode).where(
                CanvasNode.id == node_id,
                CanvasNode.canvas_id == canvas_id,
                CanvasNode.user_id == user.id,
            )
        )
        node = node_res.scalar_one_or_none()
        if node is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="节点不存在或无权访问")
        node.x = req.x
        node.y = req.y
        await db.commit()
        return {"id": node.id, "x": node.x, "y": node.y}

    @router.post("/canvases/{canvas_id}/variants")
    async def derive_variant(
        canvas_id: str,
        req: DeriveVariantReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        if not req.variant_base64:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="变体生成需要提供真实图像字节（或通过主对话配置图像模型后生成）",
            )
        raw = base64.b64decode(req.variant_base64)
        try:
            node, edge = await studio.derive_variant_node(
                db,
                user_id=user.id,
                canvas_id=canvas_id,
                source_node_id=req.source_node_id,
                title=req.title,
                prompt=req.prompt,
                variant_bytes=raw,
                node_type=req.node_type,
            )
            await db.commit()
        except (StudioAccessDeniedError, AssetAccessDeniedError) as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "node_id": node.id,
            "edge_id": edge.id,
            "asset_id": node.asset_id,
            "asset_version_id": node.asset_version_id,
        }

    @router.post("/canvases/{canvas_id}/nodes/{node_id}/send-to-video")
    async def send_node_to_video(
        canvas_id: str,
        node_id: str,
        req: SendToVideoReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            shot = await studio.attach_canvas_node_to_shot(
                db,
                user_id=user.id,
                canvas_id=canvas_id,
                node_id=node_id,
                project_id=req.project_id,
                shot_id=req.shot_id,
            )
            await db.commit()
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "shot_id": shot.id,
            "reference_asset_version_id": shot.reference_asset_version_id,
        }

    # ---- Video Projects, Shots & HyperFrames Render ----

    @router.get("/video-projects")
    async def list_video_projects(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(VideoProject)
                .where(VideoProject.user_id == user.id)
                .order_by(VideoProject.created_at.desc())
            )
        ).scalars().all()
        return [
            {
                "id": p.id,
                "title": p.title,
                "script_summary": p.script_summary,
                "rendered_asset_version_id": p.rendered_asset_version_id,
            }
            for p in rows
        ]

    @router.post("/video-projects")
    async def create_video_project(
        req: CreateVideoProjectReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            proj, shots = await studio.create_video_project(
                db,
                user_id=user.id,
                title=req.title,
                script_summary=req.script_summary,
                shots_spec=req.shots,
            )
            await db.commit()
        except AssetAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "id": proj.id,
            "title": proj.title,
            "shots": [
                {
                    "id": s.id,
                    "order_index": s.order_index,
                    "title": s.title,
                    "duration_sec": s.duration_sec,
                    "reference_asset_version_id": s.reference_asset_version_id,
                    "selected_version_id": s.selected_version_id,
                    "locked_by_user": s.locked_by_user,
                    "current_request_seq": s.current_request_seq,
                }
                for s in shots
            ],
        }

    @router.get("/video-projects/{project_id}")
    async def get_video_project(
        project_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            proj = await studio.get_video_project(db, user_id=user.id, project_id=project_id)
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

        shots = (
            await db.execute(
                select(VideoShot)
                .where(VideoShot.project_id == project_id)
                .order_by(VideoShot.order_index.asc())
            )
        ).scalars().all()
        shot_items = []
        for s in shots:
            cands = (
                await db.execute(
                    select(VideoShotCandidate)
                    .where(VideoShotCandidate.shot_id == s.id)
                    .order_by(VideoShotCandidate.created_at.asc())
                )
            ).scalars().all()
            shot_items.append(
                {
                    "id": s.id,
                    "order_index": s.order_index,
                    "title": s.title,
                    "duration_sec": s.duration_sec,
                    "prompt": s.prompt,
                    "reference_asset_version_id": s.reference_asset_version_id,
                    "selected_version_id": s.selected_version_id,
                    "locked_by_user": s.locked_by_user,
                    "current_request_seq": s.current_request_seq,
                    "candidates": [
                        {
                            "id": c.id,
                            "asset_version_id": c.asset_version_id,
                            "request_seq": c.request_seq,
                            "is_late_arrival": c.is_late_arrival,
                            "source_note": c.source_note,
                        }
                        for c in cands
                    ],
                }
            )
        return {
            "id": proj.id,
            "title": proj.title,
            "script_summary": proj.script_summary,
            "rendered_asset_version_id": proj.rendered_asset_version_id,
            "shots": shot_items,
        }

    @router.post("/video-projects/{project_id}/shots/{shot_id}/select-version")
    async def select_shot_version(
        project_id: str,
        shot_id: str,
        req: SelectShotVersionReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            shot = await studio.select_shot_version(
                db,
                user_id=user.id,
                project_id=project_id,
                shot_id=shot_id,
                asset_version_id=req.asset_version_id,
            )
            await db.commit()
        except (StudioAccessDeniedError, AssetAccessDeniedError) as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "shot_id": shot.id,
            "selected_version_id": shot.selected_version_id,
            "locked_by_user": shot.locked_by_user,
        }

    @router.post("/video-projects/{project_id}/shots/{shot_id}/callback")
    async def shot_callback(
        project_id: str,
        shot_id: str,
        req: ShotCallbackReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        if public:
            plan = await snapshot(db, cfg)
            if len(req.media_base64) > ((plan["max_upload_mb"] * 1048576 + 2) // 3) * 4:
                raise HTTPException(413, "分镜素材超过上传限制")
            if "video" not in plan["tools"] or "video" not in plan["prices"]:
                raise HTTPException(403, "视频工具未开放")
        try:
            raw = base64.b64decode(req.media_base64)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="media_base64 解码失败") from exc

        try:
            shot, cand, is_dup = await studio.handle_shot_callback(
                db,
                user_id=user.id,
                project_id=project_id,
                shot_id=shot_id,
                request_seq=req.request_seq,
                callback_idempotency_key=req.callback_idempotency_key,
                media_bytes=raw,
                credit_cost=0 if public else 30,
                source_note=req.source_note,
            )
            await db.commit()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "shot_id": shot.id,
            "selected_version_id": shot.selected_version_id,
            "locked_by_user": shot.locked_by_user,
            "candidate_id": cand.id,
            "candidate_asset_version_id": cand.asset_version_id,
            "is_late_arrival": cand.is_late_arrival,
            "is_duplicate": is_dup,
        }

    @router.post("/video-projects/{project_id}/shots/{shot_id}/regenerate")
    async def regenerate_shot(
        project_id: str,
        shot_id: str,
        req: RegenerateShotReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            shot = await studio.regenerate_single_shot(
                db,
                user_id=user.id,
                project_id=project_id,
                shot_id=shot_id,
                new_prompt=req.new_prompt,
            )
            await db.commit()
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "shot_id": shot.id,
            "current_request_seq": shot.current_request_seq,
            "prompt": shot.prompt,
        }

    @router.post("/video-projects/{project_id}/render")
    async def render_video_project(
        project_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            proj, asset_id, version_id, engine_used = await studio.render_project_with_hyperframes(
                db, user_id=user.id, project_id=project_id
            )
            await db.commit()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except StudioAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {
            "project_id": proj.id,
            "asset_id": asset_id,
            "rendered_asset_version_id": version_id,
            "engine": engine_used,
        }

    # ---- Real Sculta 3D Modeling ----

    @router.post("/sculta/model")
    async def sculta_build_model(
        req: ScultaModelReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        async with media(db, cfg, user.id, "sculta", 1):
            try:
                res = await asyncio.to_thread(
                    run_real_sculta_eval,
                    script=req.script,
                    unit=req.unit, sandbox=public,
                )
            except RuntimeError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

            asset, ver = await asset_service.create_asset(
                db,
                user_id=user.id,
                name=f"{req.name}.glb",
                kind="model3d",
                mime_type="model/gltf-binary",
                data=res.glb_bytes,
                source=f"tool:{res.engine_used}",
                summary=res.stdout_summary[:240] or "Sculta 真实引擎严格水密三维导出",
            )
            preview_ver_id: str | None = None
            if res.preview_png_bytes:
                _pa, pver = await asset_service.create_asset(
                    db,
                    user_id=user.id,
                    name=f"{req.name}_preview.png",
                    kind="image",
                    mime_type="image/png",
                    data=res.preview_png_bytes,
                    source=f"tool:{res.engine_used}:render",
                    summary="Sculta 引擎实时渲染预览图",
                )
                preview_ver_id = pver.id

        await db.commit()
        return {
            "asset_id": asset.id,
            "version_id": ver.id,
            "preview_version_id": preview_ver_id,
            "name": asset.name,
            "engine_used": res.engine_used,
            "stdout_summary": res.stdout_summary,
        }

    # ---- Real MCP Server Registry, Discovery & Revocation ----

    @router.get("/mcp/servers")
    async def list_mcp_servers(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        if public:
            plan = await snapshot(db, cfg)
            rows = await McpRegistryService.ensure_builtins(db, user_id=user.id)
            rows = [r for r in rows if (tool := "video" if r.name == "HyperFrames Studio" else "sculta")
                    in plan["tools"] and tool in plan["prices"] and sandbox.available(tool)]
        else:
            rows = await McpRegistryService.list_servers(db, user_id=user.id)
        await db.commit()
        return [
            {
                "id": s.id,
                "name": s.name,
                "kind": s.kind,
                "transport": s.transport,
                "status": s.status,
                "policy": s.policy,
                "description": s.description,
                "tools": s.tools_json,
            }
            for s in rows
        ]

    @router.post("/mcp/servers")
    async def add_mcp_server(
        req: AddMcpServerReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        discovered_tools: list[dict[str, Any]] = []
        if req.transport.strip().startswith("stdio:"):
            try:
                discovered_tools = await discover_mcp_server_tools(req.transport)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"连接 MCP 服务并发现工具失败: {exc}",
                ) from exc

        srv = await McpRegistryService.add_custom_server(
            db,
            user_id=user.id,
            name=req.name,
            transport=req.transport,
            description=req.description,
            policy=req.policy,
        )
        if discovered_tools:
            srv.tools_json = discovered_tools
        await db.commit()
        return {
            "id": srv.id,
            "name": srv.name,
            "status": srv.status,
            "policy": srv.policy,
            "tools": srv.tools_json,
        }

    @router.patch("/mcp/servers/{server_id}/policy")
    async def update_mcp_policy(
        server_id: str,
        req: UpdateMcpPolicyReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            srv = await McpRegistryService.update_policy(
                db, user_id=user.id, server_id=server_id, policy=req.policy
            )
            await db.commit()
        except McpAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"id": srv.id, "policy": srv.policy}

    @router.post("/mcp/servers/{server_id}/revoke")
    async def revoke_mcp_server(
        server_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            srv = await McpRegistryService.revoke_server(db, user_id=user.id, server_id=server_id)
            await db.commit()
        except McpAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"id": srv.id, "status": srv.status}

    @router.post("/mcp/servers/{server_id}/invoke-check")
    async def invoke_mcp_check(
        server_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            srv = await McpRegistryService.assert_callable(db, user_id=user.id, server_id=server_id)
        except (McpAccessDeniedError, McpRevokedError) as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"callable": True, "server_id": srv.id, "policy": srv.policy}

    return router
