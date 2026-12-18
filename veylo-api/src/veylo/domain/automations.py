import asyncio
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from veylo.agent.loop import AgentEngine
from veylo.domain import metering
from veylo.domain.assets import AssetService
from veylo.domain.billing import BillingService, InsufficientCreditsError
from veylo.domain.commerce import snapshot
from veylo.domain.models import (
    AgentRun,
    AutomationRun,
    AutomationSchedule,
    Conversation,
    CreditLedger,
    Usage,
    User,
)
from veylo.domain.recovery import close_run


class AutomationAccessDeniedError(PermissionError):
    pass


class AutomationPausedError(RuntimeError):
    pass


def validate_timezone(timezone_name: str) -> ZoneInfo:
    tz_clean = (timezone_name or "").strip()
    if not tz_clean:
        raise ValueError("时区不能为空")
    try:
        return ZoneInfo(tz_clean)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"无效时区: {timezone_name}") from exc


_CJK_WEEKDAY_MAP = {
    "日": "0",
    "天": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
}

_CJK_WEEKLY_RE = re.compile(r"^每(?:周|星期)([一二三四五六日天])\s+(\d{1,2}):(\d{2})$")
_CJK_DAILY_RE = re.compile(r"^每[天日]\s+(\d{1,2}):(\d{2})$")
_CJK_WORKDAY_RE = re.compile(r"^每?工作日\s+(\d{1,2}):(\d{2})$")
_CJK_MONTHLY_RE = re.compile(r"^每月(\d{1,2})[日号]\s+(\d{1,2}):(\d{2})$")
_CJK_HOURLY_RE = re.compile(r"^每小时(?:\s*(\d{1,2})分?)?$")


def _validate_hm(hour_str: str, minute_str: str, original: str) -> tuple[int, int]:
    hour = int(hour_str)
    minute = int(minute_str)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"无效的调度时间: {original}")
    return hour, minute


def resolve_cron_expression(cron_or_label: str) -> str:
    """Resolve a standard cron expression or supported Chinese schedule label into a valid 5-field cron."""
    val = (cron_or_label or "").strip()
    if not val:
        raise ValueError("cron_or_label 不能为空")
    if croniter.is_valid(val):
        return val

    m = _CJK_WEEKLY_RE.match(val)
    if m:
        dow = _CJK_WEEKDAY_MAP[m.group(1)]
        hour, minute = _validate_hm(m.group(2), m.group(3), cron_or_label)
        return f"{minute} {hour} * * {dow}"

    m = _CJK_DAILY_RE.match(val)
    if m:
        hour, minute = _validate_hm(m.group(1), m.group(2), cron_or_label)
        return f"{minute} {hour} * * *"

    m = _CJK_WORKDAY_RE.match(val)
    if m:
        hour, minute = _validate_hm(m.group(1), m.group(2), cron_or_label)
        return f"{minute} {hour} * * 1-5"

    m = _CJK_MONTHLY_RE.match(val)
    if m:
        day = int(m.group(1))
        if not (1 <= day <= 31):
            raise ValueError(f"无效的调度日期: {cron_or_label}")
        hour, minute = _validate_hm(m.group(2), m.group(3), cron_or_label)
        return f"{minute} {hour} {day} * *"

    m = _CJK_HOURLY_RE.match(val)
    if m:
        minute = int(m.group(1)) if m.group(1) is not None else 0
        if not (0 <= minute <= 59):
            raise ValueError(f"无效的调度分钟: {cron_or_label}")
        return f"{minute} * * * *"

    raise ValueError(f"无效的 Cron 或中文调度表达式: {cron_or_label}")


def validate_cron_or_label(cron_or_label: str) -> str:
    resolve_cron_expression(cron_or_label)
    return cron_or_label.strip()


def normalize_slot_utc(scheduled_at_iso: str) -> str:
    """Normalize any ISO-8601 timestamp (e.g. +08:00 or Z) to canonical UTC ISO string.

    Guarantees '2026-12-21T09:00:00+08:00' and '2026-12-21T01:00:00Z' map to the exact same slot key (P0-06).
    """
    raw = (scheduled_at_iso or "").strip()
    if not raw:
        raise ValueError("scheduled_at_iso 不能为空")
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"无效的 ISO-8601 时间格式: {scheduled_at_iso}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_next_cron_utc(
    cron_expr: str,
    timezone_name: str = "UTC",
    *,
    now_utc: datetime | None = None,
) -> str | None:
    try:
        expr = resolve_cron_expression(cron_expr)
        tz = validate_timezone(timezone_name)
        base_utc = now_utc or datetime.now(timezone.utc)
        if base_utc.tzinfo is None:
            base_utc = base_utc.replace(tzinfo=timezone.utc)
        else:
            base_utc = base_utc.astimezone(timezone.utc)
        base_local = base_utc.astimezone(tz)
        itr = croniter(expr, base_local)
        nxt_local: datetime = itr.get_next(datetime)
        return nxt_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:  # noqa: BLE001
        return None


def compute_due_slot_utc(
    cron_expr: str,
    timezone_name: str = "UTC",
    *,
    now_utc: datetime | None = None,
    window_seconds: int = 60,
    not_before_utc: datetime | None = None,
) -> str | None:
    """Return canonical UTC slot if a valid schedule became due within [now_utc - window_seconds, now_utc].

    When not_before_utc (e.g. schedule.created_at) falls between the due slot and now_utc
    (prev_utc < not_before_utc <= now_utc), returns None to avoid misfiring pre-creation slots on startup
    while preserving explicit fixed-time testing.
    """
    expr = resolve_cron_expression(cron_expr)
    tz = validate_timezone(timezone_name)
    base_utc = now_utc or datetime.now(timezone.utc)
    if base_utc.tzinfo is None:
        base_utc = base_utc.replace(tzinfo=timezone.utc)
    else:
        base_utc = base_utc.astimezone(timezone.utc)
    base_local = base_utc.astimezone(tz)
    itr = croniter(expr, base_local + timedelta(seconds=1))
    prev_local: datetime = itr.get_prev(datetime)
    prev_utc = prev_local.astimezone(timezone.utc)
    delta = (base_utc - prev_utc).total_seconds()
    if not (0 <= delta <= window_seconds):
        return None
    if not_before_utc is not None:
        created_utc = (
            not_before_utc.replace(tzinfo=timezone.utc)
            if not_before_utc.tzinfo is None
            else not_before_utc.astimezone(timezone.utc)
        )
        if prev_utc < created_utc <= base_utc:
            return None
    return prev_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


class AutomationService:
    """Timezone-aware scheduled automation that executes the REAL unified AgentEngine with UTC slot idempotency."""

    def __init__(self, asset_service: AssetService, agent_engine: AgentEngine) -> None:
        self.asset_service = asset_service
        self.agent_engine = agent_engine

    async def create_schedule(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        name: str,
        source: str = "platform",
        instruction: str,
        cron_or_label: str = "0 9 * * 1",
        timezone_name: str = "Asia/Shanghai",
        deliver_to: str = "资料空间",
    ) -> AutomationSchedule:
        clean_name = name.strip()
        clean_instruction = instruction.strip()
        if not clean_name:
            raise ValueError("自动化计划名称不能为空")
        if not clean_instruction:
            raise ValueError("自动化计划指令不能为空")
        validate_timezone(timezone_name)
        clean_cron = validate_cron_or_label(cron_or_label)

        sched = AutomationSchedule(
            user_id=user_id,
            name=clean_name, source=source,
            instruction=clean_instruction,
            cron_or_label=clean_cron,
            timezone=timezone_name.strip(),
            enabled=True,
            deliver_to=deliver_to,
        )
        db.add(sched)
        await db.flush()
        return sched

    async def get_schedule(
        self, db: AsyncSession, *, user_id: str, schedule_id: str
    ) -> AutomationSchedule:
        res = await db.execute(select(AutomationSchedule).where(AutomationSchedule.id == schedule_id))
        sched = res.scalar_one_or_none()
        if sched is None or sched.user_id != user_id:
            raise AutomationAccessDeniedError("自动化计划不存在或无权访问")
        return sched

    async def list_schedules(self, db: AsyncSession, *, user_id: str) -> list[AutomationSchedule]:
        res = await db.execute(
            select(AutomationSchedule)
            .where(AutomationSchedule.user_id == user_id)
            .order_by(AutomationSchedule.created_at.desc())
        )
        return list(res.scalars().all())

    async def set_enabled(
        self, db: AsyncSession, *, user_id: str, schedule_id: str, enabled: bool
    ) -> AutomationSchedule:
        sched = await self.get_schedule(db, user_id=user_id, schedule_id=schedule_id)
        sched.enabled = enabled
        await db.flush()
        return sched

    async def _release_held_credits_if_needed(
        self, db: AsyncSession, *, idempotency_key: str
    ) -> bool:
        """Idempotently release held credits without disturbing already settled or released ledgers."""
        ledger = (
            await db.execute(
                select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key)
            )
        ).scalar_one_or_none()
        if ledger is None or ledger.state != "held":
            return False
        try:
            entry = await db.get(Usage, idempotency_key)
            if entry:
                return await metering.finish(db, entry, release=True)
            await BillingService.release(db, idempotency_key=idempotency_key)
        except (LookupError, ValueError):
            return False
        return True

    async def trigger_slot(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        schedule_id: str,
        scheduled_at_iso: str,
        credit_cost: int = 10,
    ) -> tuple[AutomationRun, bool]:
        """Execute a scheduled slot via the REAL unified AgentEngine with atomic pre-claim UTC idempotency.

        - Normalizes scheduled_at_iso to UTC so '+08:00' and 'Z' for the same instant never double-run.
        - Atomically claims (schedule_id, canonical_slot) via AutomationRun unique constraint BEFORE
          credit hold and LLM execution so concurrent triggers execute the LLM at most once and
          never raise PendingRollbackError.
        - Releases held credits and cleanly rolls back on failure.
        """
        sched = await self.get_schedule(db, user_id=user_id, schedule_id=schedule_id)
        user_res = await db.execute(select(User).where(User.id == user_id))
        user = user_res.scalar_one_or_none()
        if user is None or not user.is_active:
            raise AutomationAccessDeniedError("用户已禁用，无法执行自动化计划")

        if not sched.enabled:
            raise AutomationPausedError(f"自动化计划 '{sched.name}' 已暂停，不启动新周期")

        canonical_slot = normalize_slot_utc(scheduled_at_iso)
        cfg = getattr(self.agent_engine, "settings", None)
        public = cfg is not None and cfg.commercial
        plan = await snapshot(db, cfg) if public else {}

        # Fast-path idempotency check
        dup_res = await db.execute(
            select(AutomationRun).where(
                AutomationRun.schedule_id == schedule_id,
                AutomationRun.scheduled_at_iso == canonical_slot,
            )
        )
        existing = dup_res.scalar_one_or_none()
        if existing is not None:
            return existing, True

        # Atomic slot claim via uq_automation_schedule_slot BEFORE credit hold or LLM invocation
        claimed_run = AutomationRun(
            schedule_id=sched.id,
            user_id=user_id,
            scheduled_at_iso=canonical_slot,
            status="running",
            summary="执行中",
            created_asset_version_id=None,
        )
        db.add(claimed_run)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            dup_res = await db.execute(
                select(AutomationRun).where(
                    AutomationRun.schedule_id == schedule_id,
                    AutomationRun.scheduled_at_iso == canonical_slot,
                )
            )
            return dup_res.scalar_one(), True

        claimed_id = claimed_run.id
        sched_id = sched.id
        sched_name = sched.name
        sched_instruction = sched.instruction
        idem_key = f"auto_{user_id}_{sched_id}_{canonical_slot}"
        held = False
        agent_run_id: str | None = None
        try:
            # Re-verify schedule enabled state right after claim to avoid racing with pause
            enabled_now = (
                await db.execute(
                    select(AutomationSchedule.enabled).where(AutomationSchedule.id == sched_id)
                )
            ).scalar_one_or_none()
            if not enabled_now:
                await db.execute(delete(AutomationRun).where(AutomationRun.id == claimed_id))
                await db.commit()
                raise AutomationPausedError(f"自动化计划 '{sched_name}' 已暂停，不启动新周期")

            if public:
                credit_cost = metering.price(plan, "automation", sched.source)
                idem_key = "automation_" + claimed_id
                entry = await metering.reserve(db, user_id, claimed_id, "automation", "platform",
                    dict(maximum=str(credit_cost), version=plan["version"]),
                    plan["max_parallel"], identifier=idem_key)
                held = True
            elif credit_cost > 0:
                await BillingService.hold(
                    db,
                    user_id=user_id,
                    idempotency_key=idem_key,
                    action=f"自动化计划执行: {sched_name}",
                    amount=credit_cost,
                )
                held = True
                await db.commit()
        except asyncio.CancelledError:
            await db.rollback()
            if credit_cost > 0:
                await self._release_held_credits_if_needed(db, idempotency_key=idem_key)
            await db.execute(
                update(AutomationRun)
                .where(
                    AutomationRun.id == claimed_id,
                    AutomationRun.status.notin_(("completed", "failed", "cancelled")),
                )
                .values(
                    status="cancelled",
                    summary="调度器停服，自动化执行已取消",
                    created_asset_version_id=None,
                )
            )
            await db.commit()
            raise
        except AutomationPausedError:
            raise
        except Exception:
            await db.rollback()
            await db.execute(delete(AutomationRun).where(AutomationRun.id == claimed_id))
            await db.commit()
            raise

        try:
            # Execute the REAL unified AgentEngine for this automation's instruction
            conv = Conversation(user_id=user_id, title=f"[自动化] {sched_name}")
            db.add(conv)
            await db.flush()

            agent_run = AgentRun(
                conversation_id=conv.id,
                user_id=user_id,
                goal=sched_instruction, source=sched.source,
                tariff={**plan, "automation_id": claimed_id} if public else {},
                model_preference="auto",
                status="queued",
            )
            db.add(agent_run)
            await db.flush()
            agent_run_id = agent_run.id
            await db.commit()

            await self.agent_engine.execute_run(db, agent_run)
            if agent_run.status != "completed" or not (agent_run.final_output or "").strip():
                if public and agent_run.status == "waiting_approval":
                    await close_run(db, user_id, agent_run.id, "定时任务需要人工授权，请在对话中执行",
                                    states=("waiting_approval",))
                if held:
                    await self._release_held_credits_if_needed(db, idempotency_key=idem_key)
                await db.execute(
                    update(AutomationRun)
                    .where(AutomationRun.id == claimed_id)
                    .values(
                        status="failed",
                        summary=f"Agent 执行未完成: {agent_run.error_message or agent_run.status}"[:300],
                        created_asset_version_id=None,
                    )
                )
                await db.commit()
                failed_run = (
                    await db.execute(select(AutomationRun).where(AutomationRun.id == claimed_id))
                ).scalar_one()
                return failed_run, False

            report_md = (
                f"# {sched_name}\n\n"
                f"- 计划时点 (UTC)：{canonical_slot}\n"
                f"- 任务指令：{sched_instruction}\n"
                f"- Agent 运行编号：{agent_run.id}\n\n"
                f"## 执行结果\n\n{agent_run.final_output}\n"
            ).encode("utf-8")

            _asset, ver = await self.asset_service.create_asset(
                db,
                user_id=user_id,
                name=f"{sched_name}_{canonical_slot}.md",
                kind="document",
                mime_type="text/markdown",
                data=report_md,
                source=f"automation:{sched_id}",
                summary=(agent_run.final_output or "")[:200],
            )

            await db.execute(
                update(AutomationRun)
                .where(AutomationRun.id == claimed_id)
                .values(
                    status="completed",
                    summary=(agent_run.final_output or "")[:300],
                    created_asset_version_id=ver.id,
                )
            )
            if public:
                await metering.finish(db, entry, fixed=credit_cost)
            elif held:
                await BillingService.settle(db, idempotency_key=idem_key)
            await db.commit()
            final_run = (
                await db.execute(select(AutomationRun).where(AutomationRun.id == claimed_id))
            ).scalar_one()
            return final_run, False
        except asyncio.CancelledError:
            await db.rollback()
            if held or credit_cost > 0:
                await self._release_held_credits_if_needed(db, idempotency_key=idem_key)
            await db.execute(
                update(AutomationRun)
                .where(
                    AutomationRun.id == claimed_id,
                    AutomationRun.status.notin_(("completed", "failed", "cancelled")),
                )
                .values(
                    status="cancelled",
                    summary="调度器停服，自动化执行已取消",
                    created_asset_version_id=None,
                )
            )
            if agent_run_id is not None:
                await db.execute(
                    update(AgentRun)
                    .where(
                        AgentRun.id == agent_run_id,
                        AgentRun.status.notin_(("completed", "failed", "cancelled")),
                    )
                    .values(
                        status="cancelled",
                        error_message="调度器停服，任务已取消",
                    )
                )
            await db.commit()
            raise
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            if held:
                await self._release_held_credits_if_needed(db, idempotency_key=idem_key)
            if public and agent_run_id:
                await close_run(db, user_id, agent_run_id, "定时任务执行中断")
            await db.execute(
                update(AutomationRun)
                .where(
                    AutomationRun.id == claimed_id,
                    AutomationRun.status.notin_(("completed", "failed", "cancelled")),
                )
                .values(
                    status="failed",
                    summary="执行异常，请检查配置或存储" if public else f"执行异常: {exc}"[:300],
                    created_asset_version_id=None,
                )
            )
            await db.commit()
            raise

    async def run_due_schedules_once(
        self,
        session_factory_provider: (
            Callable[[], async_sessionmaker[AsyncSession]] | async_sessionmaker[AsyncSession]
        ),
        *,
        now_utc: datetime | None = None,
        window_seconds: int = 60,
        credit_cost: int = 10,
    ) -> list[dict[str, Any]]:
        """Safely scan enabled schedules for active users and trigger due slots once with full isolation."""
        factory = (
            session_factory_provider
            if isinstance(session_factory_provider, async_sessionmaker)
            else session_factory_provider()
        )
        async with factory() as scan_db:
            rows = (
                await scan_db.execute(
                    select(AutomationSchedule)
                    .join(User, User.id == AutomationSchedule.user_id)
                    .where(
                        AutomationSchedule.enabled == True,  # noqa: E712
                        User.is_active == True,  # noqa: E712
                    )
                )
            ).scalars().all()
            candidates = [
                (s.id, s.user_id, s.cron_or_label, s.timezone, s.created_at)
                for s in rows
            ]

        results: list[dict[str, Any]] = []
        for sched_id, uid, cron_expr, tz_name, created_at in candidates:
            try:
                due_slot = compute_due_slot_utc(
                    cron_expr,
                    tz_name,
                    now_utc=now_utc,
                    window_seconds=window_seconds,
                    not_before_utc=created_at,
                )
            except ValueError as exc:
                results.append(
                    {
                        "schedule_id": sched_id,
                        "status": "skipped",
                        "error": str(exc),
                    }
                )
                continue
            if due_slot is None:
                continue
            async with factory() as run_db:
                try:
                    run, is_dup = await self.trigger_slot(
                        run_db,
                        user_id=uid,
                        schedule_id=sched_id,
                        scheduled_at_iso=due_slot,
                        credit_cost=credit_cost,
                    )
                    results.append(
                        {
                            "schedule_id": sched_id,
                            "run_id": run.id,
                            "scheduled_at_iso": run.scheduled_at_iso,
                            "status": run.status,
                            "is_duplicate": is_dup,
                        }
                    )
                except (
                    AutomationPausedError,
                    AutomationAccessDeniedError,
                    InsufficientCreditsError,
                    ValueError,
                ) as exc:
                    results.append(
                        {
                            "schedule_id": sched_id,
                            "scheduled_at_iso": due_slot,
                            "status": "skipped",
                            "error": str(exc),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        {
                            "schedule_id": sched_id,
                            "scheduled_at_iso": due_slot,
                            "status": "error",
                            "error": str(exc),
                        }
                    )
        return results


class AutomationScheduler:
    """Controllable in-process due-schedule runner suitable for FastAPI lifespan integration."""

    def __init__(
        self,
        service: AutomationService,
        session_factory_provider: (
            Callable[[], async_sessionmaker[AsyncSession]] | async_sessionmaker[AsyncSession]
        ),
        *,
        interval_seconds: float = 30.0,
        window_seconds: int = 60,
        credit_cost: int = 10,
    ) -> None:
        self.service = service
        self._session_factory_provider = session_factory_provider
        self.interval_seconds = interval_seconds
        self.window_seconds = window_seconds
        self.credit_cost = credit_cost
        self._tick_lock = asyncio.Lock()
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    async def tick(self, *, now_utc: datetime | None = None) -> list[dict[str, Any]]:
        async with self._tick_lock:
            cfg = getattr(getattr(self.service, "agent_engine", None), "settings", None)
            if cfg and cfg.commercial:
                async with self._session_factory_provider()() as session:
                    await metering.sweep(session)
            return await self.service.run_due_schedules_once(
                self._session_factory_provider,
                now_utc=now_utc,
                window_seconds=self.window_seconds,
                credit_cost=self.credit_cost,
            )

    def start(self) -> asyncio.Task[None]:
        if self._task is not None and not self._task.done():
            return self._task
        self._stop_event = asyncio.Event()

        async def _loop() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                try:
                    await self.tick()
                except Exception:  # noqa: BLE001
                    pass
                if self._stop_event.is_set():
                    break
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self.interval_seconds)
                except asyncio.TimeoutError:
                    continue

        self._task = asyncio.create_task(_loop())
        return self._task

    async def stop(self, grace_timeout: float = 5.0) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        task = self._task
        if task is None:
            return
        try:
            if not task.done():
                if grace_timeout > 0:
                    try:
                        await asyncio.wait_for(asyncio.shield(task), timeout=grace_timeout)
                    except asyncio.TimeoutError:
                        task.cancel()
                        try:
                            await task
                        except asyncio.CancelledError:
                            pass
                else:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
            else:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        finally:
            self._task = None
