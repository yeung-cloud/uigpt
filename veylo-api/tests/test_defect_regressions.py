import asyncio
import base64
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

import httpx
from openpyxl import Workbook
from PIL import Image
import pytest
from sqlalchemy import select

from veylo.api.app import app as default_app, create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.automations import (
    AutomationScheduler,
    AutomationService,
    compute_next_cron_utc,
)
from veylo.domain.database import create_all_tables, get_session_factory, init_engine
from veylo.domain.media_validation import validate_video_mp4_bytes
from veylo.domain.models import (
    AgentRun,
    AutomationRun,
    AutomationSchedule,
    ConversationMessage,
    RunEvent,
)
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


class GatedLLM(LLMProvider):
    """LLM that signals when sampling starts and waits on an event before returning."""

    def __init__(self, response: LLMResponse) -> None:
        self.response = response
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls: list[list[dict[str, Any]]] = []

    async def sample(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model_preference: str,
        requires_vision: bool = False,
    ) -> LLMResponse:
        self.calls.append([dict(m) for m in messages])
        self.started.set()
        await self.release.wait()
        return self.response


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
                "color=c=red:s=32x32:d=0.1",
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


def _make_multiframe_valid_mp4() -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "multi.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=64x64:rate=10:duration=1.0",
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


def _make_minimal_valid_png() -> bytes:
    im = Image.new("RGB", (16, 16), (12, 34, 56))
    buf = BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Payroll"
    ws.append(["部门", "薪酬"])
    ws.append(["研发", 3200])
    ws.append(["市场", 1620])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def _make_app_client(
    tmp_path: Path,
    llm: LLMProvider,
    *,
    openai_api_key: str = "",
):
    db_path = tmp_path / "defect_reg.db"
    settings = Settings(
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="defect-regression-secret-32bytes!",
        VEYLO_INITIAL_CREDITS=1000,
        OPENAI_API_KEY=openai_api_key,
    )
    engine = init_engine(settings.database_url)
    await create_all_tables(engine)
    storage = LocalObjectStorage(tmp_path / "storage")
    app = create_app(settings=settings, llm_provider=llm, storage=storage)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    return client, app


async def _auth(client: httpx.AsyncClient, username: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@veylo.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


# ---- Defect 1: Privacy revocation, history filtering & snapshot bypass ----


@pytest.mark.asyncio
async def test_defect1_revoked_outbound_excludes_private_turns_and_preserves_normal_turns(tmp_path: Path):
    llm = RecordingLLM([])
    client, _app = await _make_app_client(tmp_path, llm)
    async with client:
        h, _uid = await _auth(client, "priv_rev_u")

        # Turn 1: ordinary conversation turn (no private data)
        llm._script.append(LLMResponse(content="好的，后续默认用要点列表回复。", model_used="gpt-4.1"))
        r1 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "记住普通偏好：使用要点列表", "background": False},
            )
        ).json()
        cid = r1["conversation_id"]
        assert r1["status"] == "completed"

        # Turn 2: attach private spreadsheet, approve for conversation, analyze spreadsheet
        up = (
            await client.post(
                "/api/v1/assets/upload?kind=spreadsheet",
                headers=h,
                files={
                    "file": (
                        "confidential_payroll_2026.xlsx",
                        _make_xlsx_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
        ).json()
        vid = up["version_id"]

        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[
                        LLMToolCall(
                            call_id="ss_1",
                            name="spreadsheet_analyze",
                            arguments={"version_id": vid, "group_by_column": "部门", "value_column": "薪酬"},
                        )
                    ],
                ),
                LLMResponse(content="保密薪酬表合计 4820，其中研发 3200。", model_used="gpt-4.1"),
            ]
        )
        r2_init = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={
                    "conversation_id": cid,
                    "goal": "分析这份保密薪酬表",
                    "attached_version_ids": [vid],
                    "background": False,
                },
            )
        ).json()
        assert r2_init["status"] == "waiting_approval"
        r2_done = (
            await client.post(
                f"/api/v1/approvals/{r2_init['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved", "approve_for_conversation": True},
            )
        ).json()
        assert r2_done["status"] == "completed"

        # Revoke outbound authorization for the conversation
        rev = await client.post(f"/api/v1/conversations/{cid}/revoke-outbound", headers=h)
        assert rev.status_code == 200
        assert rev.json()["private_data_approved"] is False

        # Turn 3: ordinary follow-up without attachments
        llm._script.append(LLMResponse(content="普通追问已完成。", model_used="gpt-4.1"))
        r3 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"conversation_id": cid, "goal": "帮我写一段通用自我介绍", "background": False},
            )
        ).json()
        assert r3["status"] == "completed"

        # Verify LLM in Turn 3 received Turn 1 normal history, but ZERO private filename/table data
        turn3_payload = "\n".join(str(m) for m in llm.calls[-1])
        assert "记住普通偏好：使用要点列表" in turn3_payload
        assert "好的，后续默认用要点列表回复。" in turn3_payload
        assert "confidential_payroll_2026.xlsx" not in turn3_payload
        assert "4820" not in turn3_payload
        assert "3200" not in turn3_payload
        assert "保密薪酬表" not in turn3_payload

        # Verify persisted history was NOT deleted
        msgs = (await client.get(f"/api/v1/conversations/{cid}/messages", headers=h)).json()
        all_text = "\n".join(m["content"] for m in msgs)
        assert "confidential_payroll_2026.xlsx" in all_text
        assert "保密薪酬表合计 4820" in all_text


@pytest.mark.asyncio
async def test_defect1_derived_turns_during_authorized_window_filtered_after_revoke(tmp_path: Path):
    llm = RecordingLLM([])
    client, _app = await _make_app_client(tmp_path, llm)
    async with client:
        h, _uid = await _auth(client, "priv_derived_u")

        # Turn 1: ordinary turn before any private data
        llm._script.append(LLMResponse(content="好的，后续默认用要点列表回复。", model_used="gpt-4.1"))
        r1 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "记住普通偏好：使用要点列表", "background": False},
            )
        ).json()
        cid = r1["conversation_id"]
        assert r1["status"] == "completed"

        # Turn 2: attach spreadsheet & approve for conversation
        up = (
            await client.post(
                "/api/v1/assets/upload?kind=spreadsheet",
                headers=h,
                files={
                    "file": (
                        "confidential_payroll_2026.xlsx",
                        _make_xlsx_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
        ).json()
        vid = up["version_id"]

        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[
                        LLMToolCall(
                            call_id="ss_derived_1",
                            name="spreadsheet_analyze",
                            arguments={"version_id": vid, "group_by_column": "部门", "value_column": "薪酬"},
                        )
                    ],
                ),
                LLMResponse(content="保密薪酬表合计 4820，其中研发 3200。", model_used="gpt-4.1"),
            ]
        )
        r2_init = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={
                    "conversation_id": cid,
                    "goal": "分析这份保密薪酬表",
                    "attached_version_ids": [vid],
                    "background": False,
                },
            )
        ).json()
        assert r2_init["status"] == "waiting_approval"
        r2_done = (
            await client.post(
                f"/api/v1/approvals/{r2_init['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved", "approve_for_conversation": True},
            )
        ).json()
        assert r2_done["status"] == "completed"

        # Turn 3: attachment-free follow-up during authorized window (derived private turn)
        llm._script.append(LLMResponse(content="重点数字复述：合计 4820，研发 3200。", model_used="gpt-4.1"))
        r3 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={
                    "conversation_id": cid,
                    "goal": "把刚才的关键数字复述一遍",
                    "background": False,
                },
            )
        ).json()
        assert r3["status"] == "completed"

        # Verify derived Turn 3 is persistently marked via RunEvent
        factory = get_session_factory()
        async with factory() as sess:
            taint_events = (
                await sess.execute(
                    select(RunEvent).where(
                        RunEvent.run_id == r3["id"],
                        RunEvent.event_type == "privacy.private_context",
                    )
                )
            ).scalars().all()
            assert len(taint_events) >= 1

        # Revoke outbound authorization
        rev = await client.post(f"/api/v1/conversations/{cid}/revoke-outbound", headers=h)
        assert rev.status_code == 200
        assert rev.json()["private_data_approved"] is False

        # Turn 4: ordinary greeting after revocation must NOT receive Turn 2 or derived Turn 3
        llm._script.append(LLMResponse(content="你好，请问有什么可以帮您？", model_used="gpt-4.1"))
        r4 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"conversation_id": cid, "goal": "你好", "background": False},
            )
        ).json()
        assert r4["status"] == "completed"

        turn4_payload = "\n".join(str(m) for m in llm.calls[-1])
        assert "记住普通偏好：使用要点列表" in turn4_payload
        assert "好的，后续默认用要点列表回复。" in turn4_payload
        assert "confidential_payroll_2026.xlsx" not in turn4_payload
        assert "4820" not in turn4_payload
        assert "3200" not in turn4_payload
        assert "把刚才的关键数字复述一遍" not in turn4_payload
        assert "重点数字复述" not in turn4_payload

        # Persisted conversation history remains intact
        msgs = (await client.get(f"/api/v1/conversations/{cid}/messages", headers=h)).json()
        all_text = "\n".join(m["content"] for m in msgs)
        assert "重点数字复述：合计 4820" in all_text


@pytest.mark.asyncio
async def test_defect1_single_turn_approval_not_carried_and_snapshot_revoke_blocks_outbound(tmp_path: Path):
    llm = RecordingLLM([])
    client, _app = await _make_app_client(tmp_path, llm)
    async with client:
        h, _uid = await _auth(client, "priv_snap_u")
        up = (
            await client.post(
                "/api/v1/assets/upload?kind=spreadsheet",
                headers=h,
                files={"file": ("secret_budget.xlsx", _make_xlsx_bytes(), "application/octet-stream")},
            )
        ).json()
        vid = up["version_id"]

        # 1) Single-turn approval (approve_for_conversation=False) does NOT carry over to next turn
        llm._script.append(LLMResponse(content="仅本轮处理完成。", model_used="gpt-4.1"))
        r1 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"goal": "单轮分析预算", "attached_version_ids": [vid], "background": False},
            )
        ).json()
        cid = r1["conversation_id"]
        assert r1["status"] == "waiting_approval"
        r1_ok = (
            await client.post(
                f"/api/v1/approvals/{r1['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved", "approve_for_conversation": False},
            )
        ).json()
        assert r1_ok["status"] == "completed"

        # Next plain turn must NOT leak secret_budget.xlsx
        llm._script.append(LLMResponse(content="普通追问回答", model_used="gpt-4.1"))
        r2 = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"conversation_id": cid, "goal": "今天天气如何", "background": False},
            )
        ).json()
        assert r2["status"] == "completed"
        assert "secret_budget.xlsx" not in "\n".join(str(m) for m in llm.calls[-1])

        # Next turn with new attachment must require approval again
        r3_att = (
            await client.post(
                "/api/v1/runs",
                headers=h,
                json={"conversation_id": cid, "goal": "再看一次附件", "attached_version_ids": [vid], "background": False},
            )
        ).json()
        assert r3_att["status"] == "waiting_approval"
        assert r3_att["approvals"][0]["approval_type"] == "private_data_outbound"

        # 2) Approve for conversation -> triggers tool_call approval with snapshot -> revoke before resuming!
        llm._script.extend(
            [
                LLMResponse(
                    model_used="gpt-4.1",
                    tool_calls=[
                        LLMToolCall(
                            call_id="img_snap_1",
                            name="image_generate",
                            arguments={"prompt": "根据 secret_budget 画图", "title": "snap_img"},
                        )
                    ],
                ),
                LLMResponse(content="不应该在撤销后被调用", model_used="gpt-4.1"),
            ]
        )
        r3_mid = (
            await client.post(
                f"/api/v1/approvals/{r3_att['approvals'][0]['id']}/decision",
                headers=h,
                json={"decision": "approved", "approve_for_conversation": True},
            )
        ).json()
        assert r3_mid["status"] == "waiting_approval"
        tool_appr = next(a for a in r3_mid["approvals"] if a["approval_type"] == "tool_call" and a["status"] == "pending")
        calls_before_revoke = len(llm.calls)

        # Revoke outbound authorization BEFORE tool approval decision
        await client.post(f"/api/v1/conversations/{cid}/revoke-outbound", headers=h)

        # Approving the tool call must NOT bypass revocation; must pause for private_data_outbound re-approval
        r3_after_tool = (
            await client.post(
                f"/api/v1/approvals/{tool_appr['id']}/decision",
                headers=h,
                json={"decision": "approved"},
            )
        ).json()
        assert r3_after_tool["status"] == "waiting_approval"
        assert len(llm.calls) == calls_before_revoke
        re_appr = next(
            a
            for a in r3_after_tool["approvals"]
            if a["approval_type"] == "private_data_outbound" and a["status"] == "pending"
        )

        # Rejecting the re-approval cancels safely with 0 LLM calls and 0 credits spent
        r3_rej = (
            await client.post(
                f"/api/v1/approvals/{re_appr['id']}/decision",
                headers=h,
                json={"decision": "rejected"},
            )
        ).json()
        assert r3_rej["status"] == "cancelled"
        assert len(llm.calls) == calls_before_revoke
        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 1000 and me["held_credits"] == 0


# ---- Defect 2: Media decode validation before archive & billing ----


@pytest.mark.asyncio
async def test_defect2_shot_callback_rejects_non_video_bytes_zero_charge(tmp_path: Path):
    client, _app = await _make_app_client(tmp_path, RecordingLLM([]))
    async with client:
        h, _uid = await _auth(client, "media_val_u")
        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={"title": "媒体校验短片", "shots": [{"title": "镜头 1", "duration_sec": 2}]},
            )
        ).json()
        proj_id = vp["id"]
        shot_id = vp["shots"][0]["id"]

        # 1) Plain text > 64 bytes
        text_b64 = base64.b64encode(b"this is plain text pretending to be an mp4 video file 0123456789" * 2).decode("ascii")
        resp_txt = await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
            headers=h,
            json={"request_seq": 1, "callback_idempotency_key": "bad-text", "media_base64": text_b64},
        )
        assert resp_txt.status_code == 400

        # 2) Fake ftyp header with garbage body
        fake_ftyp_b64 = base64.b64encode(b"\x00\x00\x00\x18ftypisom" + b"garbage-bytes" * 10).decode("ascii")
        resp_fake = await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
            headers=h,
            json={"request_seq": 1, "callback_idempotency_key": "bad-ftyp", "media_base64": fake_ftyp_b64},
        )
        assert resp_fake.status_code == 400

        # 3) Valid PNG image masquerading as video callback
        png_b64 = base64.b64encode(_make_minimal_valid_png()).decode("ascii")
        resp_png = await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
            headers=h,
            json={"request_seq": 1, "callback_idempotency_key": "bad-png", "media_base64": png_b64},
        )
        assert resp_png.status_code == 400

        # Zero credits deducted, zero candidates archived
        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 1000 and me["held_credits"] == 0
        proj = (await client.get(f"/api/v1/video-projects/{proj_id}", headers=h)).json()
        assert len(proj["shots"][0]["candidates"]) == 0

        # 4) Real minimal valid MP4 succeeds and charges once
        mp4_b64 = base64.b64encode(_make_minimal_valid_mp4()).decode("ascii")
        ok_resp = await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
            headers=h,
            json={"request_seq": 1, "callback_idempotency_key": "good-mp4", "media_base64": mp4_b64},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["is_duplicate"] is False
        me2 = (await client.get("/api/v1/me", headers=h)).json()
        assert me2["credits"] == 970 and me2["held_credits"] == 0


@pytest.mark.asyncio
async def test_defect2_image_generate_rejects_text_payload_and_releases_credits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    llm = RecordingLLM(
        [
            LLMResponse(
                model_used="gpt-4.1",
                tool_calls=[
                    LLMToolCall(
                        call_id="img_bad_1",
                        name="image_generate",
                        arguments={"prompt": "test image", "title": "bad_img"},
                    )
                ],
            ),
            LLMResponse(content="上游返回无效图像，已退还积分。", model_used="gpt-4.1"),
        ]
    )
    client, _app = await _make_app_client(tmp_path, llm, openai_api_key="sk-test-fake-key")

    class FakeResp:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    fake_text_b64 = base64.b64encode(b"<html><body>502 Bad Gateway - not an image</body></html>" * 3).decode("ascii")
    orig_post = httpx.AsyncClient.post

    async def fake_post(self, url: Any, *args: Any, **kwargs: Any):  # noqa: ANN001
        if str(url).endswith("/images/generations"):
            return FakeResp({"data": [{"b64_json": fake_text_b64}]})
        return await orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    async with client:
        h, _uid = await _auth(client, "img_val_u")
        r1 = (await client.post("/api/v1/runs", headers=h, json={"goal": "画图", "background": False})).json()
        assert r1["status"] == "waiting_approval"
        appr_id = r1["approvals"][0]["id"]
        r1_done = (
            await client.post(
                f"/api/v1/approvals/{appr_id}/decision",
                headers=h,
                json={"decision": "approved"},
            )
        ).json()
        assert r1_done["status"] == "completed"
        assert r1_done["tool_calls"][0]["status"] == "failed"

        # Zero credits charged, zero image assets created
        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 1000 and me["held_credits"] == 0
        assets = (await client.get("/api/v1/assets", headers=h)).json()
        assert len(assets) == 0


@pytest.mark.asyncio
async def test_defect2_video_validation_rejects_truncated_and_zero_frame_nonblocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client, _app = await _make_app_client(tmp_path, RecordingLLM([]))
    full_mp4 = _make_multiframe_valid_mp4()
    # Keep ftyp + moov + first frame intact, truncate tail of mdat
    truncated_mp4 = full_mp4[: int(len(full_mp4) * 0.65)]

    async with client:
        h, _uid = await _auth(client, "media_trunc_u")
        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={"title": "截断校验短片", "shots": [{"title": "镜头 1", "duration_sec": 2}]},
            )
        ).json()
        proj_id = vp["id"]
        shot_id = vp["shots"][0]["id"]

        # Truncated video (first frame OK, later frames truncated) must be rejected with 0 charge
        trunc_b64 = base64.b64encode(truncated_mp4).decode("ascii")
        resp_trunc = await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
            headers=h,
            json={"request_seq": 1, "callback_idempotency_key": "trunc-mp4", "media_base64": trunc_b64},
        )
        assert resp_trunc.status_code == 400
        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 1000 and me["held_credits"] == 0

        # Valid multi-frame MP4 passes without blocking event loop
        ticks = 0

        async def _ticker() -> None:
            nonlocal ticks
            for _ in range(5):
                await asyncio.sleep(0)
                ticks += 1

        full_b64 = base64.b64encode(full_mp4).decode("ascii")
        ok_resp, _ = await asyncio.gather(
            client.post(
                f"/api/v1/video-projects/{proj_id}/shots/{shot_id}/callback",
                headers=h,
                json={"request_seq": 1, "callback_idempotency_key": "full-mp4", "media_base64": full_b64},
            ),
            _ticker(),
        )
        assert ok_resp.status_code == 200
        assert ticks == 5

    # Zero decoded frames from ffmpeg must be rejected even if returncode == 0
    orig_run = subprocess.run

    def _fake_zero_frame_run(cmd: list[str], *args: Any, **kwargs: Any):  # noqa: ANN001
        if cmd and Path(cmd[0]).name.startswith("ffmpeg"):
            return subprocess.CompletedProcess(cmd, 0, stdout="frame=0\nprogress=end\n", stderr="")
        return orig_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _fake_zero_frame_run)
    with pytest.raises(ValueError, match="有效视频帧"):
        validate_video_mp4_bytes(full_mp4)


# ---- Defect 3: Cancellation race & active-run read-only endpoint ----


@pytest.mark.asyncio
async def test_defect3_cancel_during_sampling_cannot_be_overwritten_and_active_run_api(tmp_path: Path):
    gated_llm = GatedLLM(LLMResponse(content="迟到的模型回复，绝不能覆盖取消状态", model_used="gpt-4.1"))
    client, app = await _make_app_client(tmp_path, gated_llm)

    async with client:
        alice_h, _aid = await _auth(client, "cancel_alice")
        bob_h, _bid = await _auth(client, "cancel_bob")

        created = (
            await client.post("/api/v1/runs", headers=alice_h, json={"goal": "耗时任务", "background": True})
        ).json()
        run_id = created["id"]
        cid = created["conversation_id"]

        # Wait until LLM sampling is actively in-flight
        await asyncio.wait_for(gated_llm.started.wait(), timeout=5.0)

        # Read-only active-run endpoint returns the running run for owner, 404 for other user
        active_resp = await client.get(f"/api/v1/conversations/{cid}/active-run", headers=alice_h)
        assert active_resp.status_code == 200
        active_body = active_resp.json()
        assert active_body["has_active_run"] is True
        assert active_body["run"]["id"] == run_id
        assert active_body["run"]["status"] == "running"

        bob_resp = await client.get(f"/api/v1/conversations/{cid}/active-run", headers=bob_h)
        assert bob_resp.status_code == 404

        # Cancel while LLM sampling is in-flight
        cancel_resp = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=alice_h)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"

        # Release the late LLM response and wait for background task to finish
        gated_llm.release.set()
        task = app.state.event_broker.get_task(run_id)
        if task is not None:
            await asyncio.wait_for(task, timeout=5.0)

        # Terminal state must remain cancelled; late reply must NOT be saved or emitted
        run_after = (await client.get(f"/api/v1/runs/{run_id}", headers=alice_h)).json()
        assert run_after["status"] == "cancelled"
        assert run_after["final_output"] is None
        event_types = [e["type"] for e in run_after["events"]]
        assert "run.completed" not in event_types

        msgs = (await client.get(f"/api/v1/conversations/{cid}/messages", headers=alice_h)).json()
        assert not any("迟到的模型回复" in m["content"] for m in msgs)

        # Active-run endpoint now reports no active run
        idle_body = (await client.get(f"/api/v1/conversations/{cid}/active-run", headers=alice_h)).json()
        assert idle_body["has_active_run"] is False
        assert idle_body["run"] is None
        assert idle_body["pending_approvals"] == []


# ---- Defect 4: Automation concurrency, timezone cron, validation & due scheduler ----


@pytest.mark.asyncio
async def test_defect4_concurrent_trigger_executes_llm_once_without_pending_rollback(tmp_path: Path):
    llm = RecordingLLM([LLMResponse(content="并发安全周报结果", model_used="gpt-4.1")], delay_sec=0.1)
    client, app = await _make_app_client(tmp_path, llm)

    async with client:
        h, uid = await _auth(client, "auto_conc_u")
        sched = (
            await client.post(
                "/api/v1/automations",
                headers=h,
                json={
                    "name": "并发触发测试",
                    "instruction": "生成一份简短周报",
                    "cron_or_label": "0 9 * * 1",
                    "timezone": "Asia/Shanghai",
                },
            )
        ).json()
        sid = sched["id"]

        svc = AutomationService(app.state.asset_service, app.state.agent_engine)
        factory = get_session_factory()

        async def _trigger(slot_iso: str):
            async with factory() as sess:
                run, is_dup = await svc.trigger_slot(
                    sess,
                    user_id=uid,
                    schedule_id=sid,
                    scheduled_at_iso=slot_iso,
                    credit_cost=10,
                )
                await sess.commit()
                return run.id, is_dup

        res_a, res_b = await asyncio.gather(
            _trigger("2026-12-21T09:00:00+08:00"),
            _trigger("2026-12-21T01:00:00Z"),
        )
        assert {res_a[1], res_b[1]} == {False, True}
        assert res_a[0] == res_b[0]
        assert len(llm.calls) == 1

        me = (await client.get("/api/v1/me", headers=h)).json()
        assert me["credits"] == 990 and me["held_credits"] == 0

        async with factory() as sess:
            rows = (
                await sess.execute(select(AutomationRun).where(AutomationRun.schedule_id == sid))
            ).scalars().all()
            assert len(rows) == 1
            assert rows[0].status == "completed"


@pytest.mark.asyncio
async def test_defect4_timezone_cron_input_validation_and_safe_due_scheduler(tmp_path: Path):
    # 09:00 Asia/Shanghai == 01:00 UTC
    nxt = compute_next_cron_utc(
        "0 9 * * *",
        "Asia/Shanghai",
        now_utc=datetime(2026, 12, 21, 0, 30, 0, tzinfo=timezone.utc),
    )
    assert nxt == "2026-12-21T01:00:00Z"

    llm = RecordingLLM([LLMResponse(content="按时区到期触发完成", model_used="gpt-4.1")])
    client, app = await _make_app_client(tmp_path, llm)

    async with client:
        h, _uid = await _auth(client, "auto_tz_u")

        # Invalid timezone rejected (400)
        bad_tz = await client.post(
            "/api/v1/automations",
            headers=h,
            json={"name": "坏时区", "instruction": "test", "cron_or_label": "0 9 * * *", "timezone": "Mars/Olympus"},
        )
        assert bad_tz.status_code == 400

        # Invalid cron rejected (400)
        bad_cron = await client.post(
            "/api/v1/automations",
            headers=h,
            json={"name": "坏Cron", "instruction": "test", "cron_or_label": "99 99 * * *", "timezone": "Asia/Shanghai"},
        )
        assert bad_cron.status_code == 400

        # Valid enabled schedule + valid disabled schedule
        s_en = (
            await client.post(
                "/api/v1/automations",
                headers=h,
                json={"name": "启用计划", "instruction": "执行日报", "cron_or_label": "0 9 * * *", "timezone": "Asia/Shanghai"},
            )
        ).json()
        s_dis = (
            await client.post(
                "/api/v1/automations",
                headers=h,
                json={"name": "停用计划", "instruction": "不应执行", "cron_or_label": "0 9 * * *", "timezone": "Asia/Shanghai"},
            )
        ).json()
        await client.post(f"/api/v1/automations/{s_dis['id']}/toggle", headers=h, json={"enabled": False})

        scheduler = AutomationScheduler(
            AutomationService(app.state.asset_service, app.state.agent_engine),
            get_session_factory,
        )
        due_time = datetime(2026, 12, 21, 1, 0, 15, tzinfo=timezone.utc)  # 09:00:15 Asia/Shanghai
        first_tick = await scheduler.tick(now_utc=due_time)
        assert len(first_tick) == 1
        assert first_tick[0]["schedule_id"] == s_en["id"]
        assert first_tick[0]["is_duplicate"] is False
        assert len(llm.calls) == 1

        # Re-ticking the same due slot is idempotent and does not call LLM again; disabled schedule never runs
        second_tick = await scheduler.tick(now_utc=due_time)
        assert len(second_tick) == 1
        assert second_tick[0]["is_duplicate"] is True
        assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_defect4_app_scheduler_entrypoint_cjk_schedule_and_precreation_guard(tmp_path: Path):
    # Module-level production app enables lifecycle scheduler; test factory defaults to disabled
    assert default_app.state.automation_scheduler_enabled is True

    # Legacy Chinese expression "每周一 09:00" resolves and computes next UTC slot properly
    nxt = compute_next_cron_utc(
        "每周一 09:00",
        "Asia/Shanghai",
        now_utc=datetime(2026, 12, 21, 0, 30, 0, tzinfo=timezone.utc),
    )
    assert nxt == "2026-12-21T01:00:00Z"

    llm = RecordingLLM(
        [
            LLMResponse(content="周一中文调度执行完成", model_used="gpt-4.1"),
            LLMResponse(content="次日按时区调度执行完成", model_used="gpt-4.1"),
        ]
    )
    client, app = await _make_app_client(tmp_path, llm)
    assert app.state.automation_scheduler_enabled is False

    async with client:
        h, _uid = await _auth(client, "auto_cjk_u")

        # Illegal Chinese / garbage labels MUST be rejected (400), never silently accepted
        for bad_label in ("随便写个中文", "每周八 09:00", "每周一 25:00", "每周一 09:99"):
            bad_resp = await client.post(
                "/api/v1/automations",
                headers=h,
                json={"name": "非法标签", "instruction": "test", "cron_or_label": bad_label, "timezone": "Asia/Shanghai"},
            )
            assert bad_resp.status_code == 400

        # Valid legacy Chinese label "每周一 09:00" is accepted and scheduled
        cjk_resp = await client.post(
            "/api/v1/automations",
            headers=h,
            json={
                "name": "周一例会简报",
                "instruction": "生成周一例会简报",
                "cron_or_label": "每周一 09:00",
                "timezone": "Asia/Shanghai",
            },
        )
        assert cjk_resp.status_code == 200
        cjk_sched = cjk_resp.json()
        assert cjk_sched["next_run_utc"] is not None

        # Pre-creation guard: schedule created at 09:00:10 Asia/Shanghai must NOT misfire 09:00:00 slot
        late_sched = (
            await client.post(
                "/api/v1/automations",
                headers=h,
                json={
                    "name": "延迟创建的日报",
                    "instruction": "执行日报",
                    "cron_or_label": "0 9 * * *",
                    "timezone": "Asia/Shanghai",
                },
            )
        ).json()

        factory = get_session_factory()
        async with factory() as sess:
            s_cjk = (
                await sess.execute(select(AutomationSchedule).where(AutomationSchedule.id == cjk_sched["id"]))
            ).scalar_one()
            s_cjk.created_at = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
            s_late = (
                await sess.execute(select(AutomationSchedule).where(AutomationSchedule.id == late_sched["id"]))
            ).scalar_one()
            s_late.created_at = datetime(2026, 12, 21, 1, 0, 10, tzinfo=timezone.utc)  # 09:00:10 Asia/Shanghai
            await sess.commit()

        scheduler = AutomationScheduler(
            AutomationService(app.state.asset_service, app.state.agent_engine),
            get_session_factory,
        )

        # Tick at Monday 09:00:20 Asia/Shanghai (01:00:20 UTC):
        # cjk_sched fires; late_sched (created at 09:00:10) must NOT misfire pre-creation 09:00:00 slot
        mon_tick = await scheduler.tick(now_utc=datetime(2026, 12, 21, 1, 0, 20, tzinfo=timezone.utc))
        assert len(mon_tick) == 1
        assert mon_tick[0]["schedule_id"] == cjk_sched["id"]
        assert mon_tick[0]["scheduled_at_iso"] == "2026-12-21T01:00:00Z"
        assert mon_tick[0]["is_duplicate"] is False
        assert len(llm.calls) == 1

        # Next day Tuesday 09:00:15 Asia/Shanghai (01:00:15 UTC):
        # late_sched now fires normally; cjk_sched (Monday-only) does not fire
        tue_tick = await scheduler.tick(now_utc=datetime(2026, 12, 22, 1, 0, 15, tzinfo=timezone.utc))
        assert len(tue_tick) == 1
        assert tue_tick[0]["schedule_id"] == late_sched["id"]
        assert tue_tick[0]["scheduled_at_iso"] == "2026-12-22T01:00:00Z"
        assert len(llm.calls) == 2
