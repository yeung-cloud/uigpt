from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.agent.loop import AgentEngine
from veylo.agent.memory_pipeline import MemoryPipelineService
from veylo.core.security import get_current_user
from veylo.domain.assets import AssetService
from veylo.domain.automations import (
    AutomationAccessDeniedError,
    AutomationPausedError,
    AutomationService,
    compute_next_cron_utc,
)
from veylo.domain.database import get_db
from veylo.domain.models import AutomationRun, User


class CreateAutomationReq(BaseModel):
    source: Literal["platform", "personal"] | None = None
    name: str = Field(min_length=1, max_length=200)
    instruction: str = Field(min_length=1)
    cron_or_label: str = "0 9 * * 1"
    timezone: str = "Asia/Shanghai"
    deliver_to: str = "资料空间"


class ToggleAutomationReq(BaseModel):
    enabled: bool


class TriggerAutomationReq(BaseModel):
    scheduled_at_iso: str = Field(min_length=1)


class ExtractMemoryReq(BaseModel):
    candidate_preference: str = Field(min_length=1)


def create_automation_router(asset_service: AssetService, agent_engine: AgentEngine) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["automations-memory"])
    svc = AutomationService(asset_service, agent_engine)

    @router.get("/automations")
    async def list_automations(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = await svc.list_schedules(db, user_id=user.id)
        return [
            {
                "id": s.id, "source": s.source,
                "name": s.name,
                "instruction": s.instruction,
                "cron_or_label": s.cron_or_label,
                "timezone": s.timezone,
                "enabled": s.enabled,
                "deliver_to": s.deliver_to,
                "next_run_utc": compute_next_cron_utc(s.cron_or_label, s.timezone) if s.enabled else None,
            }
            for s in rows
        ]

    @router.post("/automations")
    async def create_automation(
        req: CreateAutomationReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            sched = await svc.create_schedule(
                db,
                user_id=user.id,
                name=req.name, source=req.source or user.source,
                instruction=req.instruction,
                cron_or_label=req.cron_or_label,
                timezone_name=req.timezone,
                deliver_to=req.deliver_to,
            )
            await db.commit()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {
            "id": sched.id, "source": sched.source,
            "name": sched.name,
            "instruction": sched.instruction,
            "cron_or_label": sched.cron_or_label,
            "enabled": sched.enabled,
            "timezone": sched.timezone,
            "next_run_utc": compute_next_cron_utc(sched.cron_or_label, sched.timezone),
        }

    @router.post("/automations/{schedule_id}/toggle")
    async def toggle_automation(
        schedule_id: str,
        req: ToggleAutomationReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            sched = await svc.set_enabled(
                db, user_id=user.id, schedule_id=schedule_id, enabled=req.enabled
            )
            await db.commit()
        except AutomationAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"id": sched.id, "source": sched.source, "enabled": sched.enabled}

    @router.delete("/automations/{schedule_id}")
    async def delete_automation(
        schedule_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            sched = await svc.get_schedule(db, user_id=user.id, schedule_id=schedule_id)
            await db.delete(sched)
            await db.commit()
        except AutomationAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"deleted": True, "id": schedule_id}

    @router.post("/automations/{schedule_id}/trigger")
    async def trigger_automation(
        schedule_id: str,
        req: TriggerAutomationReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            run, is_dup = await svc.trigger_slot(
                db,
                user_id=user.id,
                schedule_id=schedule_id,
                scheduled_at_iso=req.scheduled_at_iso,
                credit_cost=10,
            )
            await db.commit()
        except AutomationAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except AutomationPausedError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {
            "run_id": run.id,
            "scheduled_at_iso": run.scheduled_at_iso,
            "status": run.status,
            "summary": run.summary,
            "created_asset_version_id": run.created_asset_version_id,
            "is_duplicate": is_dup,
        }

    @router.get("/automations/{schedule_id}/runs")
    async def list_automation_runs(
        schedule_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            await svc.get_schedule(db, user_id=user.id, schedule_id=schedule_id)
        except AutomationAccessDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        rows = (
            await db.execute(
                select(AutomationRun)
                .where(AutomationRun.schedule_id == schedule_id)
                .order_by(AutomationRun.created_at.desc())
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "scheduled_at_iso": r.scheduled_at_iso,
                "status": r.status,
                "summary": r.summary,
                "created_asset_version_id": r.created_asset_version_id,
            }
            for r in rows
        ]

    @router.post("/memories/extract/{run_id}")
    async def extract_memory_from_run(
        run_id: str,
        req: ExtractMemoryReq,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            result = await MemoryPipelineService.extract_from_run(
                db,
                user_id=user.id,
                run_id=run_id,
                candidate_preference=req.candidate_preference,
            )
            await db.commit()
        except PermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return result

    return router
