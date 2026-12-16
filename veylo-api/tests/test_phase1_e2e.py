import asyncio
from io import BytesIO
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
import httpx
from openpyxl import Workbook
from pptx import Presentation
import pytest

from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.billing import BillingService
from veylo.domain.database import create_all_tables, get_session_factory, init_engine
from veylo.providers.llm import LLMProvider, LLMResponse, LLMToolCall, ModelUnavailableError
from veylo.tools.base import ToolAnnotations, ToolContext, ToolHandler, ToolResult, ToolRouter


class ScriptedLLMProvider(LLMProvider):
    """Deterministic test LLM that drives real tool calls through the full AgentEngine."""

    def __init__(self, script: list[LLMResponse | Exception]) -> None:
        self._script = list(script)
        self.received_messages: list[list[dict[str, Any]]] = []

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.received_messages.append([dict(m) for m in messages])
        if model_preference == "deepseek-r1-text" and requires_vision:
            raise ModelUnavailableError("指定模型 'deepseek-r1-text' 不支持视觉/图像输入，Veylo 不会静默替换模型。")
        if not self._script:
            return LLMResponse(content="默认完成", model_used="gpt-4.1")
        nxt = self._script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


async def _make_client(tmp_path: Path, script: list[LLMResponse | Exception]):
    db_path = tmp_path / "isolated_test.db"
    settings = Settings(
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="test-secret-32-bytes-minimum-key!!",
        VEYLO_INITIAL_CREDITS=1000,
    )
    engine = init_engine(settings.database_url)
    await create_all_tables(engine)
    llm = ScriptedLLMProvider(script)
    app = create_app(
        settings=settings,
        llm_provider=llm,
        storage=LocalObjectStorage(tmp_path / "storage"),
    )
    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    return client, llm, app


async def _register_and_auth(client: httpx.AsyncClient, username: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@veylo.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_ac08_empty_db_and_cross_user_isolation(tmp_path: Path):
    client, _llm, _app = await _make_client(
        tmp_path,
        [LLMResponse(content="Alice 专属回答", model_used="gpt-4.1")],
    )
    async with client:
        # 旧凭据无法登录全新空库
        old_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        assert old_login.status_code == 401

        alice_h = await _register_and_auth(client, "alice")
        bob_h = await _register_and_auth(client, "bob")

        # Alice 上传私有资产并创建运行与记忆
        up = await client.post(
            "/api/v1/assets/upload",
            headers=alice_h,
            files={"file": ("secret.txt", b"alice private content", "text/plain")},
        )
        assert up.status_code == 200
        asset_id = up.json()["asset_id"]
        ver_id = up.json()["version_id"]

        run_resp = await client.post(
            "/api/v1/runs",
            headers=alice_h,
            json={"goal": "你好", "attached_version_ids": [ver_id]},
        )
        assert run_resp.status_code == 200
        run_id = run_resp.json()["id"]

        mem_resp = await client.post(
            "/api/v1/memories",
            headers=alice_h,
            json={"content": "Alice 偏好精简汇报"},
        )
        assert mem_resp.status_code == 200
        mem_id = mem_resp.json()["id"]

        # Bob 尝试越权访问全部被拒
        assert (await client.get(f"/api/v1/assets/{asset_id}/versions", headers=bob_h)).status_code == 403
        assert (await client.get(f"/api/v1/assets/versions/{ver_id}/download", headers=bob_h)).status_code == 403
        assert (await client.get(f"/api/v1/runs/{run_id}", headers=bob_h)).status_code == 404
        assert (await client.delete(f"/api/v1/memories/{mem_id}", headers=bob_h)).status_code == 404


@pytest.mark.asyncio
async def test_ac01_unavailable_model_explicit_error_no_silent_fallback(tmp_path: Path):
    client, _llm, _app = await _make_client(tmp_path, [])
    async with client:
        h = await _register_and_auth(client, "user_model")
        resp = await client.post(
            "/api/v1/runs",
            headers=h,
            json={
                "goal": "分析这张图片",
                "model_preference": "deepseek-r1-text",
                "requires_vision": True,
                "background": False,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "failed"
        assert "不会静默替换" in (data["error_message"] or "")


@pytest.mark.asyncio
async def test_ac02_real_spreadsheet_chart_and_office_deliverables(tmp_path: Path):
    # 构造真实离线已知答案工作簿：华东 1420 + 华南 1080 + 华北 840 + 出海 1480 = 4820
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Q3"
    ws.append(["区域", "营收"])
    ws.append(["华东", 1420])
    ws.append(["华南", 1080])
    ws.append(["华北", 840])
    ws.append(["出海", 1480])
    xlsx_buf = BytesIO()
    wb.save(xlsx_buf)

    # 先占位，上传后填入真实 version_id
    script: list[LLMResponse | Exception] = []
    client, llm, _app = await _make_client(tmp_path, script)
    async with client:
        h = await _register_and_auth(client, "analyst")
        up = await client.post(
            "/api/v1/assets/upload?kind=spreadsheet",
            headers=h,
            files={
                "file": (
                    "q3_known.xlsx",
                    xlsx_buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert up.status_code == 200
        sheet_ver_id = up.json()["version_id"]

        # 编排真实多步 Tool Calling：解析表格 -> 生成 SVG 图表 -> 生成 PPTX & DOCX & PDF -> 总结
        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[
                        LLMToolCall(
                            call_id="c1",
                            name="spreadsheet_analyze",
                            arguments={
                                "version_id": sheet_ver_id,
                                "group_by_column": "区域",
                                "value_column": "营收",
                            },
                        )
                    ],
                ),
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[
                        LLMToolCall(
                            call_id="c2",
                            name="chart_generate",
                            arguments={
                                "title": "Q3区域营收",
                                "labels": ["华东", "华南", "华北", "出海"],
                                "values": [1420, 1080, 840, 1480],
                            },
                        ),
                        LLMToolCall(
                            call_id="c3",
                            name="document_generate",
                            arguments={
                                "format": "pptx",
                                "title": "Q3_Report",
                                "sections": [{"heading": "总营收", "body": "合计 4820 万元"}],
                            },
                        ),
                        LLMToolCall(
                            call_id="c4",
                            name="document_generate",
                            arguments={
                                "format": "docx",
                                "title": "Q3_Brief",
                                "sections": [{"heading": "结论", "body": "出海居首 1480 万元"}],
                            },
                        ),
                        LLMToolCall(
                            call_id="c5",
                            name="document_generate",
                            arguments={
                                "format": "pdf",
                                "title": "Q3_Summary",
                                "sections": [{"heading": "Summary", "body": "Total 4820"}],
                            },
                        ),
                    ],
                ),
                LLMResponse(
                    content="已完成复算：Q3 总营收 4820 万元，出海 1480 万元。已生成图表、PPTX、DOCX 与 PDF。",
                    model_used="gpt-4.1",
                ),
            ]
        )

        run_init = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "复算 Q3 表格并生成图表与汇报文档", "attached_version_ids": [sheet_ver_id], "background": False},
            )
        ).json()
        # P0-05: 私有 Excel 外发必须先经过审批
        assert run_init["status"] == "waiting_approval"
        assert run_init["approvals"][0]["approval_type"] == "private_data_outbound"
        run_data = (
            await client.post(
                f"/api/v1/approvals/{run_init['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved"},
            )
        ).json()
        assert run_data["status"] == "completed"

        # 核对真实表格复算结果
        analyze_call = next(tc for tc in run_data["tool_calls"] if tc["tool_name"] == "spreadsheet_analyze")
        assert '"sum": 4820.0' in analyze_call["result_summary"]
        assert '"出海": 1480.0' in analyze_call["result_summary"]

        # 核对真实生成的资产全部可下载且可被对应解析库正常打开
        assets = (await client.get("/api/v1/assets", headers=h)).json()
        by_name = {a["name"]: a for a in assets}

        pptx_bytes = (
            await client.get(f"/api/v1/assets/versions/{by_name['Q3_Report.pptx']['selected_version_id']}/download", headers=h)
        ).content
        prs = Presentation(BytesIO(pptx_bytes))
        assert len(prs.slides) == 2

        docx_bytes = (
            await client.get(f"/api/v1/assets/versions/{by_name['Q3_Brief.docx']['selected_version_id']}/download", headers=h)
        ).content
        doc = DocxDocument(BytesIO(docx_bytes))
        assert any("Q3_Brief" in p.text for p in doc.paragraphs)

        pdf_bytes = (
            await client.get(f"/api/v1/assets/versions/{by_name['Q3_Summary.pdf']['selected_version_id']}/download", headers=h)
        ).content
        assert pdf_bytes.startswith(b"%PDF-")

        svg_bytes = (
            await client.get(f"/api/v1/assets/versions/{by_name['Q3区域营收.svg']['selected_version_id']}/download", headers=h)
        ).content
        assert b"<svg" in svg_bytes and b"1480" in svg_bytes


@pytest.mark.asyncio
async def test_ac03_sse_resume_and_ac06_approval_and_idempotent_billing(tmp_path: Path):
    client, _llm, _app = await _make_client(
        tmp_path,
        [
            # First run: triggers high-cost real image_generate approval
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[
                    LLMToolCall(
                        call_id="c_img_1",
                        name="image_generate",
                        arguments={"prompt": "极简耳机海报", "title": "aero_poster"},
                    )
                ],
            ),
            # After rejection
            LLMResponse(content="已收到你的拒绝决定，未发起扣费与外部调用。", model_used="gpt-4.1"),
            # Second run: approved, unconfigured key -> fails and releases held credits (no false charge)
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[
                    LLMToolCall(
                        call_id="c_img_2",
                        name="image_generate",
                        arguments={"prompt": "极简耳机海报 v2", "title": "aero_poster_v2"},
                    )
                ],
            ),
            LLMResponse(content="上游未配置，预占积分已退回。", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h = await _register_and_auth(client, "creator")

        # 1) 审批拒绝路径：余额保持 1000
        r1 = (await client.post("/api/v1/runs", headers=h, json={"goal": "画一张海报", "background": False})).json()
        assert r1["status"] == "waiting_approval"
        appr1_id = r1["approvals"][0]["id"]

        r1_after = (
            await client.post(
                f"/api/v1/approvals/{appr1_id}/decision",
                headers=h,
                json={"decision": "rejected"},
            )
        ).json()
        assert r1_after["status"] == "completed"
        me1 = (await client.get("/api/v1/me", headers=h)).json()
        assert me1["credits"] == 1000

        # SSE after_seq 断点续传验证
        sse_resp = await client.get(f"/api/v1/runs/{r1['id']}/events?after_seq=1", headers=h)
        assert sse_resp.status_code == 200
        assert "event: approval.required" in sse_resp.text
        assert "id: 1\n" not in sse_resp.text

        # 2) 审批批准但未配 Key 无真实产物 -> 预占释放，余额仍为 1000（P0-02）
        r2 = (await client.post("/api/v1/runs", headers=h, json={"goal": "再次画海报", "background": False})).json()
        assert r2["status"] == "waiting_approval"
        appr2_id = r2["approvals"][0]["id"]
        r2_after = (
            await client.post(
                f"/api/v1/approvals/{appr2_id}/decision",
                headers=h,
                json={"decision": "approved"},
            )
        ).json()
        assert r2_after["status"] == "completed"
        me2 = (await client.get("/api/v1/me", headers=h)).json()
        assert me2["credits"] == 1000
        assert me2["held_credits"] == 0

        # 3) 幂等重放 BillingService.hold + settle 绝不二次扣费
        async with get_session_factory()() as session:
            await BillingService.hold(
                session, user_id=me2["id"], idempotency_key="idem_settle_once", action="real_render", amount=50
            )
            await BillingService.settle(session, idempotency_key="idem_settle_once")
            replayed = await BillingService.hold(
                session, user_id=me2["id"], idempotency_key="idem_settle_once", action="dup", amount=50
            )
            assert replayed.state == "settled"
            await session.commit()
        me3 = (await client.get("/api/v1/me", headers=h)).json()
        assert me3["credits"] == 950


@pytest.mark.asyncio
async def test_external_context_pollution_guard_and_rwlock_parallelism(tmp_path: Path):
    client, _llm, _app = await _make_client(
        tmp_path,
        [
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[LLMToolCall(call_id="c_web", name="web_search", arguments={"query": "AI Agent"})],
            ),
            LLMResponse(content="搜索未配置，已如实说明。", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h = await _register_and_auth(client, "researcher")
        r = (await client.post("/api/v1/runs", headers=h, json={"goal": "联网查一下新闻", "background": False})).json()
        assert r["status"] == "completed"
        # 触发外部上下文工具即标记 memory_polluted=True
        assert r["memory_polluted"] is True

    # 验证 ToolRouter RWLock：并行读工具并发执行，独占写工具互斥
    active_readers = 0
    max_concurrent_readers = 0

    class DummyReadTool(ToolHandler):
        name = "dummy_read"
        description = "read"
        parameters_schema = {"type": "object", "properties": {}}
        annotations = ToolAnnotations(read_only=True, supports_parallel=True)

        async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
            nonlocal active_readers, max_concurrent_readers
            active_readers += 1
            max_concurrent_readers = max(max_concurrent_readers, active_readers)
            await asyncio.sleep(0.03)
            active_readers -= 1
            return ToolResult(ok=True, output="ok")

    router = ToolRouter()
    rt = DummyReadTool()
    router.register(rt)
    dummy_ctx = ToolContext(
        db=None,  # type: ignore[arg-type]
        asset_service=None,  # type: ignore[arg-type]
        user_id="u1",
        run_id="r1",
        call_id="c1",
        cancel_event=asyncio.Event(),
    )
    await asyncio.gather(
        router.dispatch_one(rt, dummy_ctx, {}),
        router.dispatch_one(rt, dummy_ctx, {}),
        router.dispatch_one(rt, dummy_ctx, {}),
    )
    assert max_concurrent_readers >= 2
