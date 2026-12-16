import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.domain.models import AgentRun, User, UserMemory

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\._\-]{12,}"),
    re.compile(r"(?i)(api[_-]?key|password|secret)\s*[:=]\s*\S+"),
]


def redact_secrets(text: str) -> str:
    """Redact potential API keys, bearer tokens, or passwords before storing memory (Codex memories/README.md L62)."""
    redacted = text
    for pat in SECRET_PATTERNS:
        redacted = pat.sub("[REDACTED]", redacted)
    return redacted


class MemoryPipelineService:
    """Two-phase memory extraction & consolidation with external-context pollution guard."""

    @staticmethod
    async def extract_from_run(
        db: AsyncSession,
        *,
        user_id: str,
        run_id: str,
        candidate_preference: str,
    ) -> dict:
        user_res = await db.execute(select(User).where(User.id == user_id))
        user = user_res.scalar_one_or_none()
        if user is None or not user.memory_enabled:
            return {"status": "skipped_memory_disabled", "memory_id": None}

        run_res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        run = run_res.scalar_one_or_none()
        if run is None or run.user_id != user_id:
            raise PermissionError("运行记录不存在或无权访问")

        # Codex external-context pollution guard (stream_events_utils.rs L181-197):
        # Never auto-write long-term preferences from runs exposed to untrusted web/external MCP data.
        if run.memory_polluted:
            audit_mem = UserMemory(
                user_id=user_id,
                content=f"[已拦截] 运行 {run.id} 包含外部不可信上下文，已阻断自动写入长期记忆。",
                source_run_id=run.id,
                external_pollution_blocked=True,
                is_active=True,
            )
            db.add(audit_mem)
            await db.flush()
            return {"status": "blocked_external_pollution", "memory_id": audit_mem.id}

        cleaned = redact_secrets(candidate_preference.strip())
        if not cleaned:
            return {"status": "skipped_empty", "memory_id": None}

        # Phase 2 consolidation: avoid duplicate identical preference entries
        existing_res = await db.execute(
            select(UserMemory).where(
                UserMemory.user_id == user_id,
                UserMemory.is_active == True,  # noqa: E712
                UserMemory.content == cleaned,
            )
        )
        existing = existing_res.scalar_one_or_none()
        if existing is not None:
            return {"status": "consolidated_existing", "memory_id": existing.id}

        mem = UserMemory(
            user_id=user_id,
            content=cleaned,
            source_run_id=run.id,
            external_pollution_blocked=False,
            is_active=True,
        )
        db.add(mem)
        await db.flush()
        return {"status": "extracted", "memory_id": mem.id, "content": cleaned}
