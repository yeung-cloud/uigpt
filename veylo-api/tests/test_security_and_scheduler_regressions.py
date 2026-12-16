import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from veylo.agent.loop import AgentEngine
from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.assets import AssetService
from veylo.domain.automations import AutomationScheduler, AutomationService
from veylo.domain.billing import BillingService
from veylo.domain.database import create_all_tables, get_session_factory, init_engine
from veylo.domain.models import (
    AgentRun,
    ApprovalRequest,
    AutomationRun,
    AutomationSchedule,
    Conversation,
    CreditAccount,
    CreditLedger,
    ToolCallRecord,
    User,
)
from veylo.providers.llm import LLMProvider, LLMResponse, LLMToolCall
from veylo.tools.base import ToolAnnotations, ToolContext, ToolHandler, ToolRouter, ToolResult


class _BlockingSearchLLM(LLMProvider):
    """Blocks inside sample() until released, then requests an open_world web_search tool."""

    def __init__(self) -> None:
        self.sampling_started = asyncio.Event()
        self.release_sampling = asyncio.Event()
        self.sample_count = 0

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.sample_count += 1
        self.sampling_started.set()
        await self.release_sampling.wait()
        return LLMResponse(
            content="",
            tool_calls=[
                LLMToolCall(
                    call_id="call_web_1",
                    name="web_search",
                    arguments={"query": "private_secret_revenue_q4"},
                )
            ],
            model_used="fake-gpt",
        )


class _OneShotToolThenTextLLM(LLMProvider):
    def __init__(self, tool_call: LLMToolCall | None = None, final_text: str = "done") -> None:
        self._tool_call = tool_call
        self._final_text = final_text
        self.calls = 0

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.calls += 1
        if self.calls == 1 and self._tool_call is not None:
            return LLMResponse(content="", tool_calls=[self._tool_call], model_used="fake-gpt")
        return LLMResponse(content=self._final_text, tool_calls=[], model_used="fake-gpt")


class _ForeverBlockingLLM(LLMProvider):
    def __init__(self) -> None:
        self.entered = asyncio.Event()

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.entered.set()
        await asyncio.Event().wait()
        return LLMResponse(content="unreachable", model_used="fake-gpt")


class _DelayedTextLLM(LLMProvider):
    def __init__(self, delay_sec: float = 0.05, text: str = "自动化日报完成") -> None:
        self.delay_sec = delay_sec
        self.text = text
        self.entered = asyncio.Event()
        self.calls = 0

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.calls += 1
        self.entered.set()
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)
        return LLMResponse(content=self.text, model_used="fake-gpt")


class _FakeWebSearchTool(ToolHandler):
    name = "web_search"
    description = "Fake open-world web search tool"
    annotations = ToolAnnotations(
        read_only=True,
        destructive=False,
        open_world=True,
        is_external_context=True,
        supports_parallel=True,
        estimated_credits=0,
        receiver="Fake Search Engine",
    )
    parameters_schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        self.calls.append(dict(arguments))
        return ToolResult(ok=True, output="search ok", is_external_context=True)


class _FakePaidOpenWorldTool(ToolHandler):
    name = "image_generate"
    description = "Fake paid open-world tool"
    annotations = ToolAnnotations(
        read_only=False,
        destructive=False,
        open_world=True,
        is_external_context=False,
        supports_parallel=False,
        estimated_credits=20,
        receiver="Fake Image Provider",
    )
    parameters_schema = {
        "type": "object",
        "properties": {"prompt": {"type": "string"}},
        "required": ["prompt"],
    }

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        self.calls.append(dict(arguments))
        return ToolResult(ok=True, output="image ok")


async def _init_isolated_env(tmp_path: Path):
    db_path = tmp_path / "test.db"
    settings = Settings(
        VEYLO_ENV="development",
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="test-secret-key-at-least-32-bytes-long-0001",
    )
    db_engine = init_engine(settings.database_url)
    await create_all_tables(db_engine)
    factory = get_session_factory()
    storage = LocalObjectStorage(settings.storage_local_dir)
    asset_service = AssetService(storage)
    return settings, factory, asset_service, storage, db_engine


# ---- ① Outbound authorization re-check before external tool dispatch ----


@pytest.mark.asyncio
async def test_revoke_during_sampling_blocks_open_world_web_search_zero_calls(tmp_path: Path) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _BlockingSearchLLM()
        fake_search = _FakeWebSearchTool()
        router = ToolRouter()
        router.register(fake_search)
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)

        async with factory() as db:
            user = User(username="u_revoke1", email="u_revoke1@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            conv = Conversation(user_id=user.id, title="private-conv", private_data_approved=True)
            db.add(conv)
            await db.flush()
            _asset, ver = await asset_service.create_asset(
                db,
                user_id=user.id,
                name="secret.txt",
                kind="document",
                mime_type="text/plain",
                data=b"TOP_SECRET_Q4_REVENUE=999999",
            )
            run = AgentRun(
                conversation_id=conv.id,
                user_id=user.id,
                goal="查一下这个私密财报对应的竞品",
                status="queued",
            )
            db.add(run)
            await db.commit()
            conv_id, run_id, ver_id = conv.id, run.id, ver.id

        async def _execute() -> AgentRun:
            async with factory() as run_db:
                r = (await run_db.execute(select(AgentRun).where(AgentRun.id == run_id))).scalar_one()
                return await engine.execute_run(run_db, r, attached_version_ids=[ver_id])

        task = asyncio.create_task(_execute())
        await asyncio.wait_for(llm.sampling_started.wait(), timeout=2.0)

        # Revoke outbound authorization WHILE model sampling is in-flight
        async with factory() as rev_db:
            await rev_db.execute(
                update(Conversation)
                .where(Conversation.id == conv_id)
                .values(private_data_approved=False)
            )
            await rev_db.commit()
        engine.mark_outbound_revoked(conv_id)

        llm.release_sampling.set()
        final_run = await asyncio.wait_for(task, timeout=2.0)

        assert len(fake_search.calls) == 0
        assert final_run.status == "waiting_approval"

        async with factory() as check_db:
            apprs = (
                await check_db.execute(
                    select(ApprovalRequest).where(
                        ApprovalRequest.run_id == run_id,
                        ApprovalRequest.approval_type == "private_data_outbound",
                        ApprovalRequest.status == "pending",
                    )
                )
            ).scalars().all()
            assert len(apprs) == 1
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_revoke_while_waiting_tool_lock_blocks_approved_paid_tool_and_releases_credits(
    tmp_path: Path,
) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _OneShotToolThenTextLLM(final_text="done")
        fake_img = _FakePaidOpenWorldTool()
        router = ToolRouter()
        router.register(fake_img)
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)

        async with factory() as db:
            user = User(username="u_lock_paid", email="u_lock_paid@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            await BillingService.get_or_create_account(db, user.id, initial_credits=1000)
            conv = Conversation(user_id=user.id, title="paid-conv", private_data_approved=True)
            db.add(conv)
            await db.flush()
            run = AgentRun(
                conversation_id=conv.id,
                user_id=user.id,
                goal="根据私密文档生成图片",
                status="waiting_approval",
            )
            db.add(run)
            await db.flush()
            tc = ToolCallRecord(
                run_id=run.id,
                user_id=user.id,
                call_id="call_img_1",
                tool_name="image_generate",
                arguments={"prompt": "secret product launch"},
                status="waiting_approval",
                credit_cost=20,
            )
            db.add(tc)
            await db.commit()
            user_id, conv_id, run_id, tc_id = user.id, conv.id, run.id, tc.id

        lock_acquired = asyncio.Event()
        release_lock = asyncio.Event()

        async def _hold_writer_lock() -> None:
            async with router._rwlock.write_lock():
                lock_acquired.set()
                await release_lock.wait()

        holder_task = asyncio.create_task(_hold_writer_lock())
        await asyncio.wait_for(lock_acquired.wait(), timeout=2.0)

        resumed_messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "goal\n[本轮附加资料：secret.txt]"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_img_1",
                        "type": "function",
                        "function": {
                            "name": "image_generate",
                            "arguments": '{"prompt": "secret product launch"}',
                        },
                    }
                ],
            },
        ]

        async def _resume() -> AgentRun:
            async with factory() as run_db:
                r = (await run_db.execute(select(AgentRun).where(AgentRun.id == run_id))).scalar_one()
                return await engine.execute_run(
                    run_db,
                    r,
                    resumed_messages=resumed_messages,
                    approved_tool_call_id=tc_id,
                    has_private_data=True,
                )

        run_task = asyncio.create_task(_resume())

        # Give execute_run time to hold credits and block on router._rwlock.write_lock()
        await asyncio.sleep(0.05)

        # Revoke outbound authorization while waiting on tool lock
        async with factory() as rev_db:
            await rev_db.execute(
                update(Conversation)
                .where(Conversation.id == conv_id)
                .values(private_data_approved=False)
            )
            await rev_db.commit()
        engine.mark_outbound_revoked(conv_id)

        release_lock.set()
        await holder_task
        final_run = await asyncio.wait_for(run_task, timeout=2.0)

        assert len(fake_img.calls) == 0
        assert final_run.status == "waiting_approval"

        async with factory() as check_db:
            acct = (
                await check_db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
            ).scalar_one()
            assert acct.held == 0
            assert acct.balance == 1000
            ledger = (
                await check_db.execute(
                    select(CreditLedger).where(CreditLedger.idempotency_key == f"tc_{user_id}_{tc_id}")
                )
            ).scalar_one_or_none()
            if ledger is not None:
                assert ledger.state == "released"
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_revoke_while_waiting_tool_lock_blocks_auto_open_world_tool(tmp_path: Path) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _OneShotToolThenTextLLM(
            tool_call=LLMToolCall(
                call_id="call_web_lock",
                name="web_search",
                arguments={"query": "derived_private_query"},
            ),
            final_text="done",
        )
        fake_search = _FakeWebSearchTool()
        router = ToolRouter()
        router.register(fake_search)
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)

        async with factory() as db:
            user = User(username="u_lock_auto", email="u_lock_auto@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            conv = Conversation(user_id=user.id, title="auto-lock-conv", private_data_approved=True)
            db.add(conv)
            await db.flush()
            _asset, ver = await asset_service.create_asset(
                db,
                user_id=user.id,
                name="doc.txt",
                kind="document",
                mime_type="text/plain",
                data=b"private content",
            )
            run = AgentRun(
                conversation_id=conv.id,
                user_id=user.id,
                goal="搜索私有内容",
                status="queued",
            )
            db.add(run)
            await db.commit()
            conv_id, run_id, ver_id = conv.id, run.id, ver.id

        lock_acquired = asyncio.Event()
        release_lock = asyncio.Event()

        async def _hold_writer_lock() -> None:
            async with router._rwlock.write_lock():
                lock_acquired.set()
                await release_lock.wait()

        holder_task = asyncio.create_task(_hold_writer_lock())
        await asyncio.wait_for(lock_acquired.wait(), timeout=2.0)

        async def _execute() -> AgentRun:
            async with factory() as run_db:
                r = (await run_db.execute(select(AgentRun).where(AgentRun.id == run_id))).scalar_one()
                return await engine.execute_run(run_db, r, attached_version_ids=[ver_id])

        run_task = asyncio.create_task(_execute())
        await asyncio.sleep(0.05)

        async with factory() as rev_db:
            await rev_db.execute(
                update(Conversation)
                .where(Conversation.id == conv_id)
                .values(private_data_approved=False)
            )
            await rev_db.commit()
        engine.mark_outbound_revoked(conv_id)

        release_lock.set()
        await holder_task
        final_run = await asyncio.wait_for(run_task, timeout=2.0)

        assert len(fake_search.calls) == 0
        assert final_run.status == "waiting_approval"
    finally:
        await db_engine.dispose()


# ---- ② Cancel waiting_approval closes pending + atomic approval decision ----


@pytest.mark.asyncio
async def test_cancel_waiting_approval_closes_pending_and_late_approve_cannot_open_conversation(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "api_cancel.db"
    settings = Settings(
        VEYLO_ENV="development",
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="test-secret-key-at-least-32-bytes-long-0002",
    )
    llm = _DelayedTextLLM(delay_sec=0.0, text="should not run")
    app = create_app(
        settings=settings,
        llm_provider=llm,
        storage=LocalObjectStorage(settings.storage_local_dir),
        enable_automation_scheduler=False,
    )
    db_engine = init_engine(settings.database_url)
    await create_all_tables(db_engine)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"username": "alice", "email": "alice@example.com", "password": "password123"},
            )
            assert reg.status_code == 200
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            up = await client.post(
                "/api/v1/assets/upload",
                headers=headers,
                files={"file": ("secret.txt", b"confidential", "text/plain")},
            )
            assert up.status_code == 200
            ver_id = up.json()["version_id"]

            run_resp = await client.post(
                "/api/v1/runs",
                headers=headers,
                json={
                    "goal": "分析这份私有资料",
                    "attached_version_ids": [ver_id],
                    "background": False,
                },
            )
            assert run_resp.status_code == 200
            run_data = run_resp.json()
            assert run_data["status"] == "waiting_approval"
            run_id = run_data["id"]
            conv_id = run_data["conversation_id"]
            assert len(run_data["approvals"]) == 1
            appr_id = run_data["approvals"][0]["id"]
            assert run_data["approvals"][0]["status"] == "pending"

            # Cancel the waiting_approval run
            cancel_resp = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers)
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["status"] == "cancelled"

            # Pending approval must be closed immediately
            get_run = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
            assert get_run.status_code == 200
            assert get_run.json()["approvals"][0]["status"] != "pending"

            active_resp = await client.get(
                f"/api/v1/conversations/{conv_id}/active-run", headers=headers
            )
            assert active_resp.status_code == 200
            assert active_resp.json()["pending_approvals"] == []

            # Late approval with approve_for_conversation=True MUST fail with 409 and NOT authorize conv
            late_resp = await client.post(
                f"/api/v1/approvals/{appr_id}/decision",
                headers=headers,
                json={"decision": "approved", "approve_for_conversation": True, "background": False},
            )
            assert late_resp.status_code == 409
            assert llm.calls == 0

            convs = await client.get("/api/v1/conversations", headers=headers)
            assert convs.status_code == 200
            target_conv = next(c for c in convs.json() if c["id"] == conv_id)
            assert target_conv["private_data_approved"] is False
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_atomic_approval_concurrency_and_cancelled_run_guards(tmp_path: Path) -> None:
    db_path = tmp_path / "api_atomic_appr.db"
    settings = Settings(
        VEYLO_ENV="development",
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="test-secret-key-at-least-32-bytes-long-0003",
    )
    llm = _DelayedTextLLM(delay_sec=0.02, text="approved ok")
    app = create_app(
        settings=settings,
        llm_provider=llm,
        storage=LocalObjectStorage(settings.storage_local_dir),
        enable_automation_scheduler=False,
    )
    db_engine = init_engine(settings.database_url)
    await create_all_tables(db_engine)
    factory = get_session_factory()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"username": "bob", "email": "bob@example.com", "password": "password123"},
            )
            assert reg.status_code == 200
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            up = await client.post(
                "/api/v1/assets/upload",
                headers=headers,
                files={"file": ("secret2.txt", b"secret-2", "text/plain")},
            )
            ver_id = up.json()["version_id"]

            # Case A: Concurrent decisions on the same pending approval -> only 1 wins (200), other gets 409
            run1 = (
                await client.post(
                    "/api/v1/runs",
                    headers=headers,
                    json={"goal": "任务1", "attached_version_ids": [ver_id], "background": False},
                )
            ).json()
            appr1_id = run1["approvals"][0]["id"]

            r1, r2 = await asyncio.gather(
                client.post(
                    f"/api/v1/approvals/{appr1_id}/decision",
                    headers=headers,
                    json={"decision": "approved", "approve_for_conversation": False, "background": False},
                ),
                client.post(
                    f"/api/v1/approvals/{appr1_id}/decision",
                    headers=headers,
                    json={"decision": "approved", "approve_for_conversation": False, "background": False},
                ),
            )
            statuses = sorted([r1.status_code, r2.status_code])
            assert statuses == [200, 409]
            assert llm.calls == 1

            # Case B: Even if an approval row is still 'pending' in DB while run is already 'cancelled',
            # deciding it MUST return 409 and MUST NOT flip Conversation.private_data_approved
            run2 = (
                await client.post(
                    "/api/v1/runs",
                    headers=headers,
                    json={"goal": "任务2", "attached_version_ids": [ver_id], "background": False},
                )
            ).json()
            run2_id = run2["id"]
            conv2_id = run2["conversation_id"]
            appr2_id = run2["approvals"][0]["id"]

            async with factory() as db:
                await db.execute(
                    update(AgentRun).where(AgentRun.id == run2_id).values(status="cancelled")
                )
                await db.commit()

            late = await client.post(
                f"/api/v1/approvals/{appr2_id}/decision",
                headers=headers,
                json={"decision": "approved", "approve_for_conversation": True, "background": False},
            )
            assert late.status_code == 409
            assert llm.calls == 1

            async with factory() as check_db:
                conv2 = (
                    await check_db.execute(select(Conversation).where(Conversation.id == conv2_id))
                ).scalar_one()
                assert conv2.private_data_approved is False
    finally:
        await db_engine.dispose()


# ---- ③ Automation cancellation, graceful stop, idempotent release, invalid schedule isolation ----


@pytest.mark.asyncio
async def test_scheduler_stop_during_blocking_llm_releases_held_credits_and_finalizes_runs(
    tmp_path: Path,
) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _ForeverBlockingLLM()
        router = ToolRouter()
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)
        svc = AutomationService(asset_service, engine)

        async with factory() as db:
            user = User(username="u_auto_cancel", email="u_auto_cancel@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            await BillingService.get_or_create_account(db, user.id, initial_credits=1000)
            sched = AutomationSchedule(
                user_id=user.id,
                name="每分钟巡检",
                instruction="汇总系统状态",
                cron_or_label="* * * * *",
                timezone="UTC",
                enabled=True,
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
            db.add(sched)
            await db.commit()
            user_id, sched_id = user.id, sched.id

        scheduler = AutomationScheduler(
            svc,
            factory,
            interval_seconds=60.0,
            window_seconds=120,
            credit_cost=10,
        )
        scheduler.start()
        await asyncio.wait_for(llm.entered.wait(), timeout=2.0)

        # Confirm credits are held while blocked in model call
        async with factory() as mid_db:
            acct_mid = (
                await mid_db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
            ).scalar_one()
            assert acct_mid.held == 10

        # Stop scheduler with short grace timeout so task.cancel() cancels the blocked LLM call
        await scheduler.stop(grace_timeout=0.05)

        async with factory() as check_db:
            acct = (
                await check_db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
            ).scalar_one()
            assert acct.held == 0
            assert acct.balance == 1000

            ledgers = (
                await check_db.execute(select(CreditLedger).where(CreditLedger.user_id == user_id))
            ).scalars().all()
            assert len(ledgers) == 1
            assert ledgers[0].state == "released"

            auto_runs = (
                await check_db.execute(
                    select(AutomationRun).where(AutomationRun.schedule_id == sched_id)
                )
            ).scalars().all()
            assert len(auto_runs) == 1
            assert auto_runs[0].status == "cancelled"

            agent_runs = (
                await check_db.execute(select(AgentRun).where(AgentRun.user_id == user_id))
            ).scalars().all()
            assert len(agent_runs) == 1
            assert agent_runs[0].status == "cancelled"
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_scheduler_graceful_stop_allows_fast_run_to_settle_and_preserves_settled_task(
    tmp_path: Path,
) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _DelayedTextLLM(delay_sec=0.05, text="优雅停服前已完成的报告")
        router = ToolRouter()
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)
        svc = AutomationService(asset_service, engine)

        async with factory() as db:
            user = User(username="u_auto_grace", email="u_auto_grace@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            await BillingService.get_or_create_account(db, user.id, initial_credits=1000)
            sched = AutomationSchedule(
                user_id=user.id,
                name="快速日报",
                instruction="生成日报",
                cron_or_label="* * * * *",
                timezone="UTC",
                enabled=True,
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
            db.add(sched)
            await db.commit()
            user_id, sched_id = user.id, sched.id

        scheduler = AutomationScheduler(
            svc,
            factory,
            interval_seconds=60.0,
            window_seconds=120,
            credit_cost=10,
        )
        scheduler.start()
        await asyncio.wait_for(llm.entered.wait(), timeout=2.0)

        # Graceful stop waits for the in-flight fast tick to complete & settle
        await scheduler.stop(grace_timeout=2.0)

        async with factory() as check_db:
            acct = (
                await check_db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
            ).scalar_one()
            assert acct.held == 0
            assert acct.balance == 990

            ledger = (
                await check_db.execute(select(CreditLedger).where(CreditLedger.user_id == user_id))
            ).scalar_one()
            assert ledger.state == "settled"

            auto_run = (
                await check_db.execute(
                    select(AutomationRun).where(AutomationRun.schedule_id == sched_id)
                )
            ).scalar_one()
            assert auto_run.status == "completed"

            # Verify idempotent cleanup helper never disturbs an already settled task
            await svc._release_held_credits_if_needed(check_db, idempotency_key=ledger.idempotency_key)
            await check_db.commit()
            await check_db.refresh(ledger)
            await check_db.refresh(acct)
            assert ledger.state == "settled"
            assert acct.balance == 990
            assert acct.held == 0
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_invalid_legacy_schedule_does_not_interrupt_other_valid_schedules(
    tmp_path: Path,
) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _DelayedTextLLM(delay_sec=0.0, text="正常计划输出")
        router = ToolRouter()
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)
        svc = AutomationService(asset_service, engine)

        now_utc = datetime(2026, 12, 16, 10, 0, 15, tzinfo=timezone.utc)
        created_at = now_utc - timedelta(days=1)

        async with factory() as db:
            user = User(username="u_auto_iso", email="u_auto_iso@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            await BillingService.get_or_create_account(db, user.id, initial_credits=1000)

            bad_cron = AutomationSchedule(
                user_id=user.id,
                name="非法旧计划-bad-cron",
                instruction="bad",
                cron_or_label="0 0 31 2 *",
                timezone="UTC",
                enabled=True,
                created_at=created_at,
            )
            bad_tz = AutomationSchedule(
                user_id=user.id,
                name="非法旧计划-bad-tz",
                instruction="bad tz",
                cron_or_label="0 10 * * *",
                timezone="Invalid/Zone",
                enabled=True,
                created_at=created_at,
            )
            good_sched = AutomationSchedule(
                user_id=user.id,
                name="合法计划",
                instruction="正常执行",
                cron_or_label="0 10 * * *",
                timezone="UTC",
                enabled=True,
                created_at=created_at,
            )
            db.add_all([bad_cron, bad_tz, good_sched])
            await db.commit()
            bad_cron_id, bad_tz_id, good_id = bad_cron.id, bad_tz.id, good_sched.id

        results = await svc.run_due_schedules_once(
            factory,
            now_utc=now_utc,
            window_seconds=60,
            credit_cost=10,
        )
        by_id = {r["schedule_id"]: r for r in results}
        assert by_id[bad_cron_id]["status"] == "skipped"
        assert by_id[bad_tz_id]["status"] == "skipped"
        assert by_id[good_id]["status"] == "completed"
    finally:
        await db_engine.dispose()


@pytest.mark.asyncio
async def test_trigger_slot_cancel_during_enabled_recheck_cleans_running_slot_without_billing_or_agent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, factory, asset_service, _storage, db_engine = await _init_isolated_env(tmp_path)
    try:
        llm = _DelayedTextLLM(delay_sec=0.0, text="should not run")
        router = ToolRouter()
        engine = AgentEngine(settings=settings, llm=llm, router=router, asset_service=asset_service)
        svc = AutomationService(asset_service, engine)

        async with factory() as db:
            user = User(username="u_auto_recheck_cancel", email="u_auto_recheck_cancel@example.com", password_hash="x")
            db.add(user)
            await db.flush()
            await BillingService.get_or_create_account(db, user.id, initial_credits=1000)
            sched = AutomationSchedule(
                user_id=user.id,
                name="复查取消回归计划",
                instruction="不应被执行",
                cron_or_label="* * * * *",
                timezone="UTC",
                enabled=True,
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
            db.add(sched)
            await db.commit()
            user_id, sched_id = user.id, sched.id

        claim_committed = False
        cancelled_once = False

        async with factory() as run_db:
            orig_commit = run_db.commit
            orig_execute = run_db.execute

            async def _tracked_commit() -> None:
                nonlocal claim_committed
                await orig_commit()
                claim_committed = True

            async def _cancel_on_enabled_recheck(statement: Any, *args: Any, **kwargs: Any) -> Any:
                nonlocal cancelled_once
                if claim_committed and not cancelled_once:
                    cancelled_once = True
                    raise asyncio.CancelledError()
                return await orig_execute(statement, *args, **kwargs)

            monkeypatch.setattr(run_db, "commit", _tracked_commit)
            monkeypatch.setattr(run_db, "execute", _cancel_on_enabled_recheck)

            with pytest.raises(asyncio.CancelledError):
                await svc.trigger_slot(
                    run_db,
                    user_id=user_id,
                    schedule_id=sched_id,
                    scheduled_at_iso="2026-12-16T10:00:00Z",
                    credit_cost=10,
                )

        assert claim_committed is True
        assert cancelled_once is True
        assert llm.calls == 0

        async with factory() as check_db:
            acct = (
                await check_db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
            ).scalar_one()
            assert acct.balance == 1000
            assert acct.held == 0

            ledgers = (
                await check_db.execute(select(CreditLedger).where(CreditLedger.user_id == user_id))
            ).scalars().all()
            assert len(ledgers) == 0

            auto_runs = (
                await check_db.execute(
                    select(AutomationRun).where(AutomationRun.schedule_id == sched_id)
                )
            ).scalars().all()
            assert len(auto_runs) == 1
            assert auto_runs[0].status == "cancelled"

            agent_runs = (
                await check_db.execute(select(AgentRun).where(AgentRun.user_id == user_id))
            ).scalars().all()
            assert len(agent_runs) == 0
    finally:
        await db_engine.dispose()
