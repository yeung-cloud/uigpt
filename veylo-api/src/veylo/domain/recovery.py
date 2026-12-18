from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from veylo.domain.models import AgentRun, ApprovalRequest, AutomationRun, ToolCallRecord


async def close_run(db, uid, rid, message, *, states=("queued", "running")):
    result = await db.execute(update(AgentRun).where(
        AgentRun.id == rid, AgentRun.user_id == uid, AgentRun.status.in_(states)
    ).values(status="failed", error_message=message))
    if not result.rowcount:
        return
    await db.execute(update(ApprovalRequest).where(
        ApprovalRequest.user_id == uid, ApprovalRequest.run_id == rid,
        ApprovalRequest.status == "pending").values(status="cancelled", decided_at=datetime.now(timezone.utc)))
    await db.execute(update(ToolCallRecord).where(
        ToolCallRecord.user_id == uid, ToolCallRecord.run_id == rid,
        ToolCallRecord.status.in_(("pending", "running", "waiting_approval"))).values(status="cancelled"))


async def close_stale(db, now):
    # Skip locked owners and in-flight jobs. Never replay a request with unknown outcome.
    cutoff = now - timedelta(hours=1)
    runs = await db.execute(select(AgentRun.id, AgentRun.user_id).where(
        AgentRun.status.in_(("queued", "running")), AgentRun.updated_at < cutoff
    ).limit(100).with_for_update(skip_locked=True))
    for rid, uid in runs:
        await close_run(db, uid, rid, "执行超时或中断，请检查任务用量")
    slots = await db.execute(select(AutomationRun.id, AutomationRun.user_id).where(
        AutomationRun.status == "running", AutomationRun.created_at < cutoff
    ).limit(100).with_for_update(skip_locked=True))
    for sid, uid in slots:
        await db.execute(update(AutomationRun).where(AutomationRun.id == sid,
            AutomationRun.user_id == uid, AutomationRun.status == "running"
        ).values(status="failed", summary="定时执行中断，未自动重试"))
