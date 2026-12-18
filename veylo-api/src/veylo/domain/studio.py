import asyncio

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.core import sandbox
from veylo.domain.assets import AssetAccessDeniedError, AssetService
from veylo.domain.billing import BillingService
from veylo.domain.commerce import snapshot
from veylo.domain.media_validation import validate_video_mp4_bytes
from veylo.domain.metering import media
from veylo.domain.models import (
    CanvasEdge,
    CanvasNode,
    StudioCanvas,
    VideoProject,
    VideoShot,
    VideoShotCandidate,
)
from veylo.mcp.builtin_engines import render_real_hyperframes_project


class StudioAccessDeniedError(PermissionError):
    pass


class StudioService:
    """Manages Image Infinite Canvas and Video Storyboard/Timeline state machines."""

    def __init__(self, asset_service: AssetService) -> None:
        self.asset_service = asset_service
        self.cfg = getattr(asset_service, "cfg", None)
        self.public = bool(self.cfg and self.cfg.commercial)

    # ---- Image Infinite Canvas ----

    async def create_canvas(self, db: AsyncSession, *, user_id: str, title: str) -> StudioCanvas:
        canvas = StudioCanvas(user_id=user_id, title=title)
        db.add(canvas)
        await db.flush()
        return canvas

    async def get_canvas(self, db: AsyncSession, *, user_id: str, canvas_id: str) -> StudioCanvas:
        res = await db.execute(select(StudioCanvas).where(StudioCanvas.id == canvas_id))
        canvas = res.scalar_one_or_none()
        if canvas is None or canvas.user_id != user_id:
            raise StudioAccessDeniedError("画布不存在或无权访问")
        return canvas

    async def add_source_node(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        canvas_id: str,
        asset_id: str,
        asset_version_id: str,
        title: str,
        x: int = 60,
        y: int = 120,
    ) -> CanvasNode:
        await self.get_canvas(db, user_id=user_id, canvas_id=canvas_id)
        # Validate asset ownership AND asset_id <-> version_id consistency (zero cross-tenant pollution)
        asset, _ver, _ = await self.asset_service.get_version_bytes(
            db, user_id=user_id, version_id=asset_version_id
        )
        if asset.id != asset_id:
            raise AssetAccessDeniedError("资产版本与指定 asset_id 不匹配")
        node = CanvasNode(
            canvas_id=canvas_id,
            user_id=user_id,
            title=title,
            node_type="source",
            asset_id=asset.id,
            asset_version_id=asset_version_id,
            x=x,
            y=y,
        )
        db.add(node)
        await db.flush()
        return node

    async def derive_variant_node(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        canvas_id: str,
        source_node_id: str,
        title: str,
        prompt: str,
        variant_bytes: bytes,
        node_type: str = "variant",
    ) -> tuple[CanvasNode, CanvasEdge]:
        """Create a new version of the shared asset (preserving original v1) and attach a DAG edge."""
        await self.get_canvas(db, user_id=user_id, canvas_id=canvas_id)
        src_res = await db.execute(
            select(CanvasNode).where(CanvasNode.id == source_node_id, CanvasNode.canvas_id == canvas_id)
        )
        src = src_res.scalar_one_or_none()
        if src is None or src.user_id != user_id:
            raise StudioAccessDeniedError("源节点不存在或无权访问")

        new_ver = await self.asset_service.add_version(
            db,
            user_id=user_id,
            asset_id=src.asset_id,
            data=variant_bytes,
            source=f"canvas:{node_type}",
            summary=prompt,
            parent_version_id=src.asset_version_id,
            select_as_current=True,
        )

        node = CanvasNode(
            canvas_id=canvas_id,
            user_id=user_id,
            title=title,
            node_type=node_type,
            asset_id=src.asset_id,
            asset_version_id=new_ver.id,
            x=src.x + 320,
            y=src.y,
            prompt=prompt,
        )
        db.add(node)
        await db.flush()

        edge = CanvasEdge(
            canvas_id=canvas_id,
            from_node_id=src.id,
            to_node_id=node.id,
            label=node_type,
        )
        db.add(edge)
        await db.flush()
        return node, edge

    # ---- Video Storyboard & Shot State Machine ----

    async def create_video_project(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        title: str,
        script_summary: str,
        shots_spec: list[dict],
    ) -> tuple[VideoProject, list[VideoShot]]:
        proj = VideoProject(user_id=user_id, title=title, script_summary=script_summary)
        db.add(proj)
        await db.flush()

        shots: list[VideoShot] = []
        for idx, spec in enumerate(shots_spec, start=1):
            ref_vid = spec.get("reference_asset_version_id")
            if ref_vid:
                # Enforce ownership of referenced asset version
                await self.asset_service.get_version_bytes(db, user_id=user_id, version_id=str(ref_vid))
            shot = VideoShot(
                project_id=proj.id,
                user_id=user_id,
                order_index=idx,
                title=spec.get("title", f"镜头 {idx:02d}"),
                duration_sec=int(spec.get("duration_sec", 4)),
                prompt=spec.get("prompt", ""),
                reference_asset_version_id=ref_vid,
            )
            db.add(shot)
            shots.append(shot)
        await db.flush()
        return proj, shots

    async def get_video_project(
        self, db: AsyncSession, *, user_id: str, project_id: str
    ) -> VideoProject:
        res = await db.execute(select(VideoProject).where(VideoProject.id == project_id))
        proj = res.scalar_one_or_none()
        if proj is None or proj.user_id != user_id:
            raise StudioAccessDeniedError("视频项目不存在或无权访问")
        return proj

    async def attach_canvas_node_to_shot(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        canvas_id: str,
        node_id: str,
        project_id: str,
        shot_id: str,
    ) -> VideoShot:
        """AC04/AC04a: Send canvas node to video shot via shared asset_version_id (zero re-upload)."""
        await self.get_canvas(db, user_id=user_id, canvas_id=canvas_id)
        await self.get_video_project(db, user_id=user_id, project_id=project_id)

        node_res = await db.execute(
            select(CanvasNode).where(CanvasNode.id == node_id, CanvasNode.canvas_id == canvas_id)
        )
        node = node_res.scalar_one_or_none()
        if node is None or node.user_id != user_id:
            raise StudioAccessDeniedError("画布节点不存在或无权访问")

        shot_res = await db.execute(
            select(VideoShot).where(VideoShot.id == shot_id, VideoShot.project_id == project_id)
        )
        shot = shot_res.scalar_one_or_none()
        if shot is None or shot.user_id != user_id:
            raise StudioAccessDeniedError("视频镜头不存在或无权访问")

        shot.reference_asset_version_id = node.asset_version_id
        await db.flush()
        return shot

    async def select_shot_version(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        project_id: str,
        shot_id: str,
        asset_version_id: str,
    ) -> VideoShot:
        """Manually select and lock a version for the shot."""
        await self.get_video_project(db, user_id=user_id, project_id=project_id)
        shot_res = await db.execute(
            select(VideoShot).where(VideoShot.id == shot_id, VideoShot.project_id == project_id)
        )
        shot = shot_res.scalar_one_or_none()
        if shot is None or shot.user_id != user_id:
            raise StudioAccessDeniedError("视频镜头不存在或无权访问")

        # Validate candidate belongs to shot or asset belongs to user
        await self.asset_service.get_version_bytes(db, user_id=user_id, version_id=asset_version_id)
        shot.selected_version_id = asset_version_id
        shot.locked_by_user = True
        await db.flush()
        return shot

    async def handle_shot_callback(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        project_id: str,
        shot_id: str,
        request_seq: int,
        callback_idempotency_key: str,
        media_bytes: bytes,
        credit_cost: int = 30,
        source_note: str = "shot_generation_callback",
    ) -> tuple[VideoShot, VideoShotCandidate, bool]:
        """AC05 & AC05a:
        - Duplicate callback with same idempotency_key is a no-op (no duplicate candidate, no double charge).
        - Late callback (request_seq < current_request_seq or locked_by_user=True) is preserved as a
          viewable candidate with is_late_arrival=True and NEVER overwrites user's manual selection.
        Returns (shot, candidate, is_duplicate).
        """
        if not media_bytes or len(media_bytes) < 32:
            raise ValueError("回调未提供有效媒体内容，拒绝归档与扣费")

        await self.get_video_project(db, user_id=user_id, project_id=project_id)
        shot_res = await db.execute(
            select(VideoShot).where(VideoShot.id == shot_id, VideoShot.project_id == project_id)
        )
        shot = shot_res.scalar_one_or_none()
        if shot is None or shot.user_id != user_id:
            raise StudioAccessDeniedError("视频镜头不存在或无权访问")

        # Idempotent deduplication check
        dup_res = await db.execute(
            select(VideoShotCandidate).where(
                VideoShotCandidate.shot_id == shot_id,
                VideoShotCandidate.callback_idempotency_key == callback_idempotency_key,
            )
        )
        existing = dup_res.scalar_one_or_none()
        if existing is not None:
            return shot, existing, True

        # Decode-validate real MP4 video bytes BEFORE holding credits or archiving
        if self.public:
            credit_cost = 0
            if not sandbox.available("video"):
                raise ValueError("媒体校验环境不可用")
            plan = await snapshot(db, self.cfg)
            if len(media_bytes) > plan["max_upload_mb"] * 1048576:
                raise ValueError("分镜素材超过上传限制")
            async with media(db, self.cfg, user_id, "video", 0):
                await asyncio.to_thread(validate_video_mp4_bytes, media_bytes, sandbox=True)
            # The isolated validation above committed its concurrency slot.
            # Lock and recheck before publishing any bytes to object storage.
            shot = await db.scalar(select(VideoShot).where(
                VideoShot.id == shot_id, VideoShot.project_id == project_id,
                VideoShot.user_id == user_id).with_for_update().execution_options(populate_existing=True))
            if not shot:
                raise StudioAccessDeniedError("镜头已失效")
            existing = await db.scalar(select(VideoShotCandidate).where(
                VideoShotCandidate.shot_id == shot_id,
                VideoShotCandidate.callback_idempotency_key == callback_idempotency_key))
            if existing:
                return shot, existing, True
        else:
            await asyncio.to_thread(validate_video_mp4_bytes, media_bytes)

        # Idempotent credit hold scoped by user_id + shot_id + callback_idempotency_key
        idem_key = f"shot_cb_{user_id}_{shot_id}_{callback_idempotency_key}"
        held = False
        if credit_cost > 0:
            await BillingService.hold(
                db,
                user_id=user_id,
                idempotency_key=idem_key,
                action=f"视频镜头生成: {shot.title}",
                amount=credit_cost,
            )
            held = True

        try:
            _asset, ver = await self.asset_service.create_asset(
                db,
                user_id=user_id,
                name=f"{shot.title}_seq{request_seq}.mp4",
                kind="video",
                mime_type="video/mp4",
                data=media_bytes,
                source=source_note,
                summary=f"镜头 {shot.order_index} 请求 #{request_seq} 生成结果",
            )

            # Atomic conditional update on video_shots:
            # Guarantees a concurrent manual lock (locked_by_user=True) or newer request_seq
            # can NEVER be overwritten by an in-flight older callback (P0-07).
            upd = await db.execute(
                update(VideoShot)
                .where(
                    VideoShot.id == shot.id,
                    VideoShot.user_id == user_id,
                    VideoShot.locked_by_user == False,  # noqa: E712
                    VideoShot.current_request_seq <= request_seq,
                )
                .values(selected_version_id=ver.id)
            )
            is_late = upd.rowcount == 0

            cand = VideoShotCandidate(
                shot_id=shot.id,
                user_id=user_id,
                asset_version_id=ver.id,
                request_seq=request_seq,
                callback_idempotency_key=callback_idempotency_key,
                is_late_arrival=is_late,
                source_note=source_note,
            )
            async with db.begin_nested():
                db.add(cand)
                await db.flush()
        except IntegrityError:
            if self.public:
                raise
            if held:
                await BillingService.release(db, idempotency_key=idem_key)
            dup_res = await db.execute(
                select(VideoShotCandidate).where(
                    VideoShotCandidate.shot_id == shot_id,
                    VideoShotCandidate.callback_idempotency_key == callback_idempotency_key,
                )
            )
            await db.refresh(shot)
            return shot, dup_res.scalar_one(), True
        except Exception:
            if held:
                await BillingService.release(db, idempotency_key=idem_key)
            raise

        if held:
            await BillingService.settle(db, idempotency_key=idem_key)

        await db.flush()
        await db.refresh(shot)
        return shot, cand, False

    async def regenerate_single_shot(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        project_id: str,
        shot_id: str,
        new_prompt: str | None = None,
    ) -> VideoShot:
        """AC05: Regenerate only target shot (increment request_seq), leaving other shots untouched."""
        await self.get_video_project(db, user_id=user_id, project_id=project_id)
        shot_res = await db.execute(
            select(VideoShot).where(VideoShot.id == shot_id, VideoShot.project_id == project_id)
        )
        shot = shot_res.scalar_one_or_none()
        if shot is None or shot.user_id != user_id:
            raise StudioAccessDeniedError("视频镜头不存在或无权访问")

        shot.current_request_seq += 1
        if new_prompt is not None:
            shot.prompt = new_prompt
        await db.flush()
        return shot

    async def render_project_with_hyperframes(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        project_id: str,
    ) -> tuple[VideoProject, str, str, str]:
        """Compose REAL user-selected shot assets into a playable MP4 via HyperFrames / FFmpeg."""
        proj = await self.get_video_project(db, user_id=user_id, project_id=project_id)
        shots_res = await db.execute(
            select(VideoShot)
            .where(VideoShot.project_id == project_id)
            .order_by(VideoShot.order_index.asc())
        )
        shots = list(shots_res.scalars().all())

        if self.public and (len(shots) > 16 or any(not 1 <= s.duration_sec <= 60 for s in shots)):
            raise ValueError("单次最多合成 16 个镜头，每镜 1 至 60 秒")
        shot_media: list[tuple[bytes, str, int]] = []
        for s in shots:
            vid = s.selected_version_id or s.reference_asset_version_id
            if not vid:
                continue
            asset, _ver, raw = await self.asset_service.get_version_bytes(
                db, user_id=user_id, version_id=vid
            )
            if raw and len(raw) >= 16:
                shot_media.append((raw, asset.mime_type, s.duration_sec))
                if self.public and sum(len(m[0]) for m in shot_media) > 64 * 1048576:
                    raise ValueError("分镜素材总大小超过限制")

        if not shot_media:
            raise ValueError("视频项目尚未绑定任何真实分镜素材，拒绝生成空占位视频。")

        duration = sum(m[2] for m in shot_media)
        async with media(db, self.cfg, user_id, "video", duration) as measurement:
            if self.public:
                from veylo.mcp.builtin_engines import _compose_real_shots_with_ffmpeg
                render_res = await asyncio.to_thread(_compose_real_shots_with_ffmpeg,
                    shot_media=shot_media, title=proj.title, sandbox=True)
                measurement["units"] = render_res.duration_sec
            else:
                render_res = await asyncio.to_thread(
                    render_real_hyperframes_project, shot_media=shot_media, title=proj.title,
                    subtitle=proj.script_summary[:60] if proj.script_summary else proj.title,
                )
            asset, ver = await self.asset_service.create_asset(
                db,
                user_id=user_id,
                name=f"{proj.title}_rendered.mp4",
                kind="video",
                mime_type="video/mp4",
                data=render_res.mp4_bytes,
                source=f"tool:{render_res.engine_used}",
                summary=f"真实分镜合成成片（{render_res.shot_count} 镜 / {render_res.duration_sec}s / {render_res.engine_used}）",
            )
            proj.rendered_asset_version_id = ver.id
            await db.flush()
        return proj, asset.id, ver.id, render_res.engine_used
