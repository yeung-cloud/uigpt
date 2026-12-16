import asyncio
import base64
from io import BytesIO
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any

import httpx
from PIL import Image
from pypdf import PdfReader
import pytest

from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.database import create_all_tables, get_session_factory, init_engine
from veylo.domain.studio import StudioService
from veylo.providers.llm import LLMProvider, LLMResponse, LLMToolCall


class RecordingLLM(LLMProvider):
    def __init__(self, script: list[LLMResponse], delay_sec: float = 0.0) -> None:
        self._script = list(script)
        self.delay_sec = delay_sec
        self.calls: list[list[dict[str, Any]]] = []

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)
        self.calls.append([dict(m) for m in messages])
        if not self._script:
            return LLMResponse(content="默认完成", model_used="gpt-4.1")
        return self._script.pop(0)


async def _make_app_client(tmp_path: Path, script: list[LLMResponse], delay_sec: float = 0.0):
    db_path = tmp_path / "remediation.db"
    settings = Settings(
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="remediation-secret-32-bytes-min!!",
        VEYLO_INITIAL_CREDITS=1000,
    )
    engine = init_engine(settings.database_url)
    await create_all_tables(engine)
    llm = RecordingLLM(script, delay_sec=delay_sec)
    storage = LocalObjectStorage(tmp_path / "storage")
    app = create_app(settings=settings, llm_provider=llm, storage=storage)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    return client, llm, app, storage


async def _auth(client: httpx.AsyncClient, username: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@veylo.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


@pytest.mark.asyncio
async def test_r02_multi_turn_three_rounds_preserve_full_history(tmp_path: Path):
    client, llm, _app, _st = await _make_app_client(
        tmp_path,
        [
            LLMResponse(content="第一轮回答：项目代号是星辰。", model_used="gpt-4.1"),
            LLMResponse(content="第二轮回答：预算为 50 万。", model_used="gpt-4.1"),
            LLMResponse(content="第三轮综合：星辰项目预算 50 万。", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h, _ = await _auth(client, "multi_turn_u")
        r1 = (
            await client.post("/api/v1/runs", headers=h, json={"goal": "记住项目代号星辰", "background": False})
        ).json()
        cid = r1["conversation_id"]

        await client.post(
            "/api/v1/runs",
            headers=h,
            json={"conversation_id": cid, "goal": "预算设为 50 万", "background": False},
        )
        r3 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"conversation_id": cid, "goal": "汇总代号和预算", "background": False},
            )
        ).json()
        assert r3["status"] == "completed"

        # 核实第 3 轮传给模型的消息真实包含第 1 轮与第 2 轮的用户问题和助手回复
        round3_msgs = llm.calls[2]
        flat = "\n".join(str(m.get("content", "")) for m in round3_msgs)
        assert "记住项目代号星辰" in flat
        assert "第一轮回答：项目代号是星辰。" in flat
        assert "预算设为 50 万" in flat
        assert "第二轮回答：预算为 50 万。" in flat

        # 核实刷新后可通过会话消息接口完整恢复 6 条历史消息
        msgs = (await client.get(f"/api/v1/conversations/{cid}/messages", headers=h)).json()
        assert len(msgs) == 6


@pytest.mark.asyncio
async def test_r04_chinese_pdf_full_text_and_table_zero_truncation(tmp_path: Path):
    long_chinese_body = (
        "Veylo 智能体工作台面向中文办公与创作场景，支持完整的中文排版、自动换行与多页分页能力。" * 12
        + "\n【文档完整结尾校验点-2026】"
    )
    client, _llm, _app, _st = await _make_app_client(
        tmp_path,
        [
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[
                    LLMToolCall(
                        call_id="pdf_1",
                        name="document_generate",
                        arguments={
                            "format": "pdf",
                            "title": "Veylo 中文长文档验收报告",
                            "sections": [
                                {
                                    "heading": "一、核心结论与长正文测试",
                                    "body": long_chinese_body,
                                    "table": [["区域", "营收(万元)"], ["华东", "1420"], ["出海", "1480"]],
                                }
                            ],
                        },
                    )
                ],
            ),
            LLMResponse(content="中文 PDF 已生成", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h, _ = await _auth(client, "pdf_user")
        r = (
            await client.post("/api/v1/runs", headers=h, json={"goal": "生成中文 PDF", "background": False})
        ).json()
        assert r["status"] == "completed"

        assets = (await client.get("/api/v1/assets", headers=h)).json()
        pdf_asset = next(a for a in assets if a["name"].endswith(".pdf"))
        pdf_bytes = (
            await client.get(f"/api/v1/assets/versions/{pdf_asset['selected_version_id']}/download", headers=h)
        ).content

        # 使用 pypdf 真实提取生成后的 PDF 全部文本，核对中文与结尾锚点
        reader = PdfReader(BytesIO(pdf_bytes))
        extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "Veylo" in extracted
        assert "中文长文档验收报告" in extracted
        assert "华东" in extracted and "1480" in extracted
        assert "文档完整结尾校验点-2026" in extracted
        assert "???" not in extracted


@pytest.mark.asyncio
async def test_r05_background_run_immediate_return_and_live_sse(tmp_path: Path):
    client, _llm, _app, _st = await _make_app_client(
        tmp_path,
        [LLMResponse(content="后台异步执行完成", model_used="gpt-4.1")],
        delay_sec=0.15,
    )
    async with client:
        h, _ = await _auth(client, "bg_user")
        # background=True 立即返回 queued 与 run_id，不阻塞等待模型采样结束
        created = (
            await client.post("/api/v1/runs", headers=h, json={"goal": "后台执行测试", "background": True})
        ).json()
        assert created["status"] == "queued"
        run_id = created["id"]

        # 实时订阅 SSE 直到完成事件到达
        sse = await client.get(f"/api/v1/runs/{run_id}/events?after_seq=0", headers=h)
        assert sse.status_code == 200
        assert "event: run.started" in sse.text
        assert "event: run.completed" in sse.text
        assert "后台异步执行完成" in sse.text


@pytest.mark.asyncio
async def test_p0_05_private_data_outbound_approval_and_p0_02_no_charge_on_unconfigured_image(tmp_path: Path):
    client, llm, _app, _st = await _make_app_client(
        tmp_path,
        [
            # After outbound approval, model tries real image_generate (unconfigured -> must fail & release credits)
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[
                    LLMToolCall(
                        call_id="img_1",
                        name="image_generate",
                        arguments={"prompt": "极简工业耳机", "title": "test_img"},
                    )
                ],
            ),
            LLMResponse(content="图像供应商未配置，未扣费。", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h, _ = await _auth(client, "priv_user")
        up = (
            await client.post(
                "/api/v1/assets/upload?kind=spreadsheet",
                headers=h,
                files={"file": ("salary_private.xlsx", b"private-data-bytes", "application/octet-stream")},
            )
        ).json()

        # 1) 未授权私有资料外发时：在调用外部模型前直接暂停，LLM 调用次数必须为 0
        r1 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "分析私有薪酬表", "attached_version_ids": [up["version_id"]], "background": False},
            )
        ).json()
        assert r1["status"] == "waiting_approval"
        assert r1["approvals"][0]["approval_type"] == "private_data_outbound"
        assert len(llm.calls) == 0

        # 拒绝外发 -> 终止且仍为 0 次外部模型调用
        r1_rej = (
            await client.post(
                f"/api/v1/approvals/{r1['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "rejected"},
            )
        ).json()
        assert r1_rej["status"] == "cancelled"
        assert len(llm.calls) == 0

        # 2) 重新发起并批准外发（会话级免确认）-> 进入工具审批 -> 批准 image_generate -> 未配 Key 失败释放预占
        r2 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "批准后生图", "attached_version_ids": [up["version_id"]], "background": False},
            )
        ).json()
        r2_out = (
            await client.post(
                f"/api/v1/approvals/{r2['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved", "approve_for_conversation": True},
            )
        ).json()
        # Now paused on image_generate high-cost approval
        assert r2_out["status"] == "waiting_approval"
        tool_appr = next(a for a in r2_out["approvals"] if a["approval_type"] == "tool_call")

        r2_final = (
            await client.post(
                f"/api/v1/approvals/{tool_appr['id']}/decision",
                headers=h,
                json={"decision": "approved"},
            )
        ).json()
        assert r2_final["status"] == "completed"
        # 未配置图像 Key 无真实文件产出 -> 积分必须仍为 1000（绝不错误扣费）
        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 1000
        assert me["held_credits"] == 0


@pytest.mark.asyncio
async def test_r08_real_selected_shots_composed_and_verified_by_frame_pixels(tmp_path: Path):
    client, _llm, _app, _st = await _make_app_client(tmp_path, [])
    async with client:
        h, _ = await _auth(client, "video_pixel_user")

        def _solid_png(rgb: tuple[int, int, int]) -> bytes:
            im = Image.new("RGB", (320, 180), rgb)
            b = BytesIO()
            im.save(b, format="PNG")
            return b.getvalue()

        red_up = (
            await client.post(
                "/api/v1/assets/upload?kind=image",
                headers=h,
                files={"file": ("shot_red.png", _solid_png((220, 30, 30)), "image/png")},
            )
        ).json()
        blue_up = (
            await client.post(
                "/api/v1/assets/upload?kind=image",
                headers=h,
                files={"file": ("shot_blue.png", _solid_png((30, 60, 230)), "image/png")},
            )
        ).json()

        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={
                    "title": "红蓝实镜合成",
                    "shots": [
                        {"title": "红镜", "duration_sec": 2, "reference_asset_version_id": red_up["version_id"]},
                        {"title": "蓝镜", "duration_sec": 2, "reference_asset_version_id": blue_up["version_id"]},
                    ],
                },
            )
        ).json()

        render = (await client.post(f"/api/v1/video-projects/{vp['id']}/render", headers=h)).json()
        mp4_bytes = (
            await client.get(f"/api/v1/assets/versions/{render['rendered_asset_version_id']}/download", headers=h)
        ).content

        ffmpeg = shutil.which("ffmpeg")
        assert ffmpeg is not None
        with tempfile.TemporaryDirectory() as td:
            mp4_path = Path(td) / "out.mp4"
            mp4_path.write_bytes(mp4_bytes)
            f1 = Path(td) / "f1.png"
            f2 = Path(td) / "f2.png"
            subprocess.run([ffmpeg, "-y", "-ss", "0.5", "-i", str(mp4_path), "-frames:v", "1", str(f1)], check=True, capture_output=True)
            subprocess.run([ffmpeg, "-y", "-ss", "2.5", "-i", str(mp4_path), "-frames:v", "1", str(f2)], check=True, capture_output=True)

            p1 = Image.open(f1).convert("RGB").getpixel((160, 90))
            p2 = Image.open(f2).convert("RGB").getpixel((160, 90))
            assert p1[0] > 180 and p1[2] < 80, f"镜头1应为红色，实际像素: {p1}"
            assert p2[2] > 180 and p2[0] < 80, f"镜头2应为蓝色，实际像素: {p2}"


def _make_minimal_valid_mp4() -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "tiny.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=green:s=32x32:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out),
            ],
            check=True,
            capture_output=True,
            timeout=15,
        )
        return out.read_bytes()


@pytest.mark.asyncio
async def test_r09_two_session_concurrent_manual_lock_not_overwritten_by_callback(tmp_path: Path):
    client, _llm, app, _st = await _make_app_client(tmp_path, [])
    async with client:
        h, uid = await _auth(client, "lock_race_user")
        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={"title": "并发锁定测试", "shots": [{"title": "镜头1", "duration_sec": 2}]},
            )
        ).json()
        proj_id = vp["id"]
        shot_id = vp["shots"][0]["id"]

        valid_mp4_bytes = _make_minimal_valid_mp4()
        manual_up = (
            await client.post(
                "/api/v1/assets/upload?kind=video",
                headers=h,
                files={"file": ("manual.mp4", valid_mp4_bytes, "video/mp4")},
            )
        ).json()
        manual_vid = manual_up["version_id"]

        # 模拟双会话并发：会话 A 先打开读到未锁定状态，会话 B 立即手动锁定并提交，随后会话 A 执行回调
        factory = get_session_factory()
        studio = StudioService(app.state.asset_service)

        async with factory() as sess_a:
            # 会话 A 先读
            await studio.get_video_project(sess_a, user_id=uid, project_id=proj_id)
            # 期间独立会话 B 手动锁定版本并提交
            async with factory() as sess_b:
                await studio.select_shot_version(
                    sess_b, user_id=uid, project_id=proj_id, shot_id=shot_id, asset_version_id=manual_vid
                )
                await sess_b.commit()

            # 会话 A 继续处理迟到回调
            shot_after, cand, _dup = await studio.handle_shot_callback(
                sess_a,
                user_id=uid,
                project_id=proj_id,
                shot_id=shot_id,
                request_seq=1,
                callback_idempotency_key="race-cb-001",
                media_bytes=valid_mp4_bytes,
            )
            await sess_a.commit()
            assert shot_after.locked_by_user is True
            assert shot_after.selected_version_id == manual_vid
            assert cand.is_late_arrival is True


@pytest.mark.asyncio
async def test_r10_automation_runs_real_agent_and_normalizes_timezone_slots(tmp_path: Path):
    client, _llm, _app, _st = await _make_app_client(
        tmp_path,
        [
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[LLMToolCall(call_id="m1", name="math_compute", arguments={"expression": "241 + 135"})],
            ),
            LLMResponse(content="经过 math_compute 精确计算，241 + 135 = 376。", model_used="gpt-4.1"),
        ],
    )
    async with client:
        h, _ = await _auth(client, "auto_real_u")
        sched = (
            await client.post(
                "/api/v1/automations",
                headers=h,
                json={"name": "自动算术任务", "instruction": "计算 241+135 并给出结果"},
            )
        ).json()
        sid = sched["id"]

        # 使用 +08:00 触发：应真实算出 376 并归档
        r1 = (
            await client.post(
                f"/api/v1/automations/{sid}/trigger",
                headers=h,
                json={"scheduled_at_iso": "2026-12-21T09:00:00+08:00"},
            )
        ).json()
        assert r1["is_duplicate"] is False
        assert r1["status"] == "completed"
        md_bytes = (
            await client.get(f"/api/v1/assets/versions/{r1['created_asset_version_id']}/download", headers=h)
        ).text
        assert "376" in md_bytes

        # 使用同一时刻的 UTC 'Z' 格式再次触发：必须判定重复，不重复执行、不二次扣费
        r2 = (
            await client.post(
                f"/api/v1/automations/{sid}/trigger",
                headers=h,
                json={"scheduled_at_iso": "2026-12-21T01:00:00Z"},
            )
        ).json()
        assert r2["is_duplicate"] is True
        assert r2["run_id"] == r1["run_id"]
        assert (await client.get("/api/v1/me", headers=h)).json()["credits"] == 990


@pytest.mark.asyncio
async def test_r11_real_third_party_mcp_discovery_agent_call_and_revocation(tmp_path: Path):
    # 编写一个真实基于官方 MCP SDK 的 stdio 测试服务器
    mcp_script = tmp_path / "echo_mcp_server.py"
    mcp_script.write_text(
        """
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("VeyloTestMCP")

@mcp.tool()
def echo_reverse(text: str) -> str:
    \"\"\"Reverse input text.\"\"\"
    return text[::-1]

if __name__ == "__main__":
    mcp.run(transport="stdio")
""",
        encoding="utf-8",
    )

    client, llm, _app, _st = await _make_app_client(tmp_path, [])
    async with client:
        h, _ = await _auth(client, "mcp_real_u")
        transport_str = f"stdio:{sys.executable} {mcp_script}"

        added = (
            await client.post(
                "/api/v1/mcp/servers",
                headers=h,
                json={
                    "name": "Real Reverse MCP",
                    "transport": transport_str,
                    "policy": "approve",
                },
            )
        ).json()
        srv_id = added["id"]
        assert any(t["name"] == "echo_reverse" for t in added["tools"])

        dyn_tool_name = f"mcp__{srv_id[:8]}__echo_reverse"
        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[LLMToolCall(call_id="mcp_c1", name=dyn_tool_name, arguments={"text": "Veylo2026"})],
                ),
                LLMResponse(content="MCP 工具返回：6202olyeV", model_used="gpt-4.1"),
            ]
        )

        r1 = (
            await client.post("/api/v1/runs", headers=h, json={"goal": "用 MCP 反转 Veylo2026", "background": False})
        ).json()
        assert r1["status"] == "completed"
        mcp_tc = next(tc for tc in r1["tool_calls"] if tc["tool_name"] == dyn_tool_name)
        assert "6202olyeV" in (mcp_tc["result_summary"] or "")

        # 撤销后再次发起调用，工具不再暴露给 Agent（立即失效）
        await client.post(f"/api/v1/mcp/servers/{srv_id}/revoke", headers=h)
        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[LLMToolCall(call_id="mcp_c2", name=dyn_tool_name, arguments={"text": "blocked"})],
                ),
                LLMResponse(content="工具已不可用", model_used="gpt-4.1"),
            ]
        )
        r2 = (
            await client.post("/api/v1/runs", headers=h, json={"goal": "撤销后再试", "background": False})
        ).json()
        assert r2["status"] == "completed"
        assert not any(tc["tool_name"] == dyn_tool_name and tc["status"] == "completed" for tc in r2["tool_calls"])


@pytest.mark.asyncio
async def test_r12_real_sculta_wasm_cli_engine_produces_glb_and_png(tmp_path: Path):
    client, _llm, _app, _st = await _make_app_client(tmp_path, [])
    async with client:
        h, _ = await _auth(client, "sculta_real_u")
        resp = await client.post(
            "/api/v1/sculta/model",
            headers=h,
            json={
                "name": "beveled_enclosure",
                "unit": "mm",
                "script": (
                    "enclosure = box(30, 20, 12, z0=0) "
                    "| bevel(vertical, 2, segs=2) "
                    "| shell(1.5, open_top=true)"
                ),
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["engine_used"] in ("sculta-3d-wasm-cli", "sculta-native-cli")
        assert "WT=ok" in data["stdout_summary"]

        glb = (await client.get(f"/api/v1/assets/versions/{data['version_id']}/download", headers=h)).content
        magic, version, total_len = struct.unpack("<4sII", glb[:12])
        assert magic == b"glTF" and version == 2 and total_len == len(glb)
        assert len(glb) > 1024  # Real beveled+shelled mesh, not a fake 8-vertex cube

        assert data["preview_version_id"] is not None
        png = (await client.get(f"/api/v1/assets/versions/{data['preview_version_id']}/download", headers=h)).content
        assert png.startswith(b"\x89PNG")
