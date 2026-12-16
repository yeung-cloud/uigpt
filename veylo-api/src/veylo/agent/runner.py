import asyncio
from collections.abc import AsyncGenerator
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from veylo.domain.models import AgentRun, RunEvent

TERMINAL_OR_PAUSED_STATUSES = {"completed", "failed", "cancelled", "waiting_approval"}


class RunEventBroker:
    """Real-time per-run event broadcaster supporting live SSE streaming and after_seq resume.

    Persists every event to DB first; notifies all active subscribers immediately via
    asyncio.Condition (and optionally mirrors to Redis pub/sub when configured).
    """

    def __init__(self) -> None:
        self._conditions: dict[str, asyncio.Condition] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def _cond(self, run_id: str) -> asyncio.Condition:
        c = self._conditions.get(run_id)
        if c is None:
            c = asyncio.Condition()
            self._conditions[run_id] = c
        return c

    async def notify(self, run_id: str) -> None:
        cond = self._cond(run_id)
        async with cond:
            cond.notify_all()

    def register_task(self, run_id: str, task: asyncio.Task[Any]) -> None:
        self._tasks[run_id] = task

        def _cleanup(_t: asyncio.Task[Any]) -> None:
            self._tasks.pop(run_id, None)

        task.add_done_callback(_cleanup)

    def get_task(self, run_id: str) -> asyncio.Task[Any] | None:
        return self._tasks.get(run_id)

    async def stream_events(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        run_id: str,
        after_seq: int = 0,
        poll_timeout: float = 0.5,
    ) -> AsyncGenerator[str, None]:
        """Yield SSE frames for all events with seq > after_seq, staying live while run is active."""
        last_seq = after_seq
        cond = self._cond(run_id)

        while True:
            async with session_factory() as db:
                ev_res = await db.execute(
                    select(RunEvent)
                    .where(RunEvent.run_id == run_id, RunEvent.seq > last_seq)
                    .order_by(RunEvent.seq.asc())
                )
                new_events = list(ev_res.scalars().all())
                run_res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
                run = run_res.scalar_one_or_none()
                status = run.status if run else "failed"

            for ev in new_events:
                last_seq = ev.seq
                payload_out = {
                    "seq": ev.seq,
                    "type": ev.event_type,
                    "payload": {
                        k: v for k, v in (ev.payload or {}).items() if k != "messages_snapshot"
                    },
                }
                data_str = json.dumps(payload_out, ensure_ascii=False)
                yield f"id: {ev.seq}\nevent: {ev.event_type}\ndata: {data_str}\n\n"

            if status in TERMINAL_OR_PAUSED_STATUSES:
                # Re-check once more in case final event was flushed concurrently
                async with session_factory() as db:
                    tail_res = await db.execute(
                        select(RunEvent)
                        .where(RunEvent.run_id == run_id, RunEvent.seq > last_seq)
                        .order_by(RunEvent.seq.asc())
                    )
                    for ev in tail_res.scalars().all():
                        last_seq = ev.seq
                        payload_out = {
                            "seq": ev.seq,
                            "type": ev.event_type,
                            "payload": {
                                k: v for k, v in (ev.payload or {}).items() if k != "messages_snapshot"
                            },
                        }
                        yield f"id: {ev.seq}\nevent: {ev.event_type}\ndata: {json.dumps(payload_out, ensure_ascii=False)}\n\n"
                break

            async with cond:
                try:
                    await asyncio.wait_for(cond.wait(), timeout=poll_timeout)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
