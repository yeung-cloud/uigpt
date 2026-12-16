import base64
from io import BytesIO
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

import httpx
from PIL import Image
import pytest

from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.database import create_all_tables, init_engine
from veylo.providers.llm import LLMProvider, LLMResponse


class DummyLLM(LLMProvider):
    async def sample(self, *, messages, tools, model_preference, requires_vision=False) -> LLMResponse:
        return LLMResponse(content="ok", model_used="gpt-4.1")


async def _make_client(tmp_path: Path):
    db_path = tmp_path / "phase2_test.db"
    settings = Settings(
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="phase2-secret-32-bytes-minimum-key!",
        VEYLO_INITIAL_CREDITS=1000,
    )
    engine = init_engine(settings.database_url)
    await create_all_tables(engine)
    app = create_app(
        settings=settings,
        llm_provider=DummyLLM(),
        storage=LocalObjectStorage(tmp_path / "storage"),
    )
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def _auth(client: httpx.AsyncClient, username: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@veylo.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_ac04_ac04a_shared_asset_canvas_variants_to_video_zero_reupload(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        h = await _auth(client, "designer")

        # 1) 初始原图上传至统一资料空间 (v1)
        up = await client.post(
            "/api/v1/assets/upload?kind=image",
            headers=h,
            files={"file": ("aero_hero.png", b"\x89PNG-base-v1", "image/png")},
        )
        assert up.status_code == 200
        asset_id = up.json()["asset_id"]
        v1_id = up.json()["version_id"]

        # 2) 创建图片画布并挂接原图节点，派生 2 个变体
        canvas_id = (await client.post("/api/v1/canvases", headers=h, json={"title": "Aero 画布"})).json()["id"]
        src_node_id = (
            await client.post(
                f"/api/v1/canvases/{canvas_id}/nodes",
                headers=h,
                json={"asset_id": asset_id, "asset_version_id": v1_id, "title": "原图 v1"},
            )
        ).json()["id"]

        v1_b64 = base64.b64encode(b"\x89PNG-variant-1-real-bytes").decode("ascii")
        v2_b64 = base64.b64encode(b"\x89PNG-variant-2-real-bytes").decode("ascii")
        var1 = (
            await client.post(
                f"/api/v1/canvases/{canvas_id}/variants",
                headers=h,
                json={"source_node_id": src_node_id, "title": "变体 1 影棚", "prompt": "影棚柔光", "variant_base64": v1_b64},
            )
        ).json()
        var2 = (
            await client.post(
                f"/api/v1/canvases/{canvas_id}/variants",
                headers=h,
                json={"source_node_id": src_node_id, "title": "变体 2 暗夜", "prompt": "暗夜轮廓光", "variant_base64": v2_b64},
            )
        ).json()

        # 3) 将变体 1 送入视频工作台镜头 1（零重传）
        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={"title": "Aero 短片", "shots": [{"title": "镜头 1", "duration_sec": 3}]},
            )
        ).json()
        shot1_id = vp["shots"][0]["id"]

        sent = (
            await client.post(
                f"/api/v1/canvases/{canvas_id}/nodes/{var1['node_id']}/send-to-video",
                headers=h,
                json={"project_id": vp["id"], "shot_id": shot1_id},
            )
        ).json()
        assert sent["reference_asset_version_id"] == var1["asset_version_id"]

        # 4) 验证原图 v1 与两个变体全部可找回
        versions = (await client.get(f"/api/v1/assets/{asset_id}/versions", headers=h)).json()
        version_ids = {v["id"] for v in versions}
        assert {v1_id, var1["asset_version_id"], var2["asset_version_id"]}.issubset(version_ids)
        v1_bytes = (await client.get(f"/api/v1/assets/versions/{v1_id}/download", headers=h)).content
        assert v1_bytes == b"\x89PNG-base-v1"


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
                "color=c=blue:s=32x32:d=0.1",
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
async def test_ac05_ac05a_late_callback_duplicate_idempotency_and_single_shot_regen(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        h = await _auth(client, "director")

        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={
                    "title": "三镜短片",
                    "shots": [
                        {"title": "镜头 1", "duration_sec": 2},
                        {"title": "镜头 2", "duration_sec": 2},
                        {"title": "镜头 3", "duration_sec": 2},
                    ],
                },
            )
        ).json()
        proj_id = vp["id"]
        s1_id, s2_id, s3_id = [s["id"] for s in vp["shots"]]

        valid_mp4_bytes = _make_minimal_valid_mp4()
        valid_media_b64 = base64.b64encode(valid_mp4_bytes).decode("ascii")
        # 镜头 1 正常回调生成
        cb1 = (
            await client.post(
                f"/api/v1/video-projects/{proj_id}/shots/{s1_id}/callback",
                headers=h,
                json={"request_seq": 1, "callback_idempotency_key": "cb-s1-001", "media_base64": valid_media_b64},
            )
        ).json()
        assert cb1["is_duplicate"] is False
        s1_selected_ver = cb1["selected_version_id"]

        # 重复回调到达：不新增候选、不二次扣费（余额应仍为 970）
        cb1_dup = (
            await client.post(
                f"/api/v1/video-projects/{proj_id}/shots/{s1_id}/callback",
                headers=h,
                json={"request_seq": 1, "callback_idempotency_key": "cb-s1-001", "media_base64": valid_media_b64},
            )
        ).json()
        assert cb1_dup["is_duplicate"] is True
        assert (await client.get("/api/v1/me", headers=h)).json()["credits"] == 970

        # AC05a: 镜头 3 发起重生成（seq=2）并由用户手动锁定一个版本
        await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{s3_id}/regenerate",
            headers=h,
            json={"new_prompt": "新镜头 3 运镜"},
        )
        manual_up = await client.post(
            "/api/v1/assets/upload?kind=video",
            headers=h,
            files={"file": ("manual_s3.mp4", valid_mp4_bytes, "video/mp4")},
        )
        manual_ver_id = manual_up.json()["version_id"]
        await client.post(
            f"/api/v1/video-projects/{proj_id}/shots/{s3_id}/select-version",
            headers=h,
            json={"asset_version_id": manual_ver_id},
        )

        # 较早请求（seq=1）迟到返回：必须保留为候选且绝不覆盖用户手动锁定版本！
        late_cb = (
            await client.post(
                f"/api/v1/video-projects/{proj_id}/shots/{s3_id}/callback",
                headers=h,
                json={"request_seq": 1, "callback_idempotency_key": "cb-s3-late-001", "media_base64": valid_media_b64},
            )
        ).json()
        assert late_cb["is_late_arrival"] is True
        assert late_cb["selected_version_id"] == manual_ver_id
        assert late_cb["locked_by_user"] is True

        # 重新打开项目核对：镜头 3 仍为手动锁定版本，迟到版本在候选列表，镜头 1 & 2 未受影响
        reloaded = (await client.get(f"/api/v1/video-projects/{proj_id}", headers=h)).json()
        shots_by_id = {s["id"]: s for s in reloaded["shots"]}
        assert shots_by_id[s3_id]["selected_version_id"] == manual_ver_id
        assert len(shots_by_id[s3_id]["candidates"]) == 1
        assert shots_by_id[s3_id]["candidates"][0]["is_late_arrival"] is True
        assert shots_by_id[s1_id]["selected_version_id"] == s1_selected_ver
        assert shots_by_id[s2_id]["current_request_seq"] == 1


@pytest.mark.asyncio
async def test_ac07_sculta_glb_and_hyperframes_playable_mp4(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        h = await _auth(client, "maker")

        # 1) 真实 Sculta 0.4.7 引擎建模导出标准二进制 glTF 2.0 (.glb)
        m3d = (
            await client.post(
                "/api/v1/sculta/model",
                headers=h,
                json={"name": "aero_cup", "script": "cup = cyl(15, 25, z0=0) | shell(2, open_top=true)", "unit": "mm"},
            )
        ).json()
        assert "WT=ok" in m3d["stdout_summary"]
        glb_bytes = (await client.get(f"/api/v1/assets/versions/{m3d['version_id']}/download", headers=h)).content
        magic, version, total_len = struct.unpack("<4sII", glb_bytes[:12])
        assert magic == b"glTF"
        assert version == 2
        assert total_len == len(glb_bytes)

        # 2) 上传真实分镜图并用真实 HyperFrames CLI 合成可播放 MP4 成片
        im = Image.new("RGB", (320, 180), (40, 120, 210))
        img_buf = BytesIO()
        im.save(img_buf, format="PNG")
        shot_img = (
            await client.post(
                "/api/v1/assets/upload?kind=image",
                headers=h,
                files={"file": ("shot1.png", img_buf.getvalue(), "image/png")},
            )
        ).json()

        vp = (
            await client.post(
                "/api/v1/video-projects",
                headers=h,
                json={
                    "title": "HyperFrames 验收短片",
                    "shots": [
                        {"title": "镜头 1", "duration_sec": 1, "reference_asset_version_id": shot_img["version_id"]},
                        {"title": "镜头 2", "duration_sec": 1, "reference_asset_version_id": shot_img["version_id"]},
                    ],
                },
            )
        ).json()
        render = (await client.post(f"/api/v1/video-projects/{vp['id']}/render", headers=h)).json()
        assert render["engine"] in ("hyperframes-cli", "ffmpeg-real-shot-composer")
        mp4_bytes = (
            await client.get(f"/api/v1/assets/versions/{render['rendered_asset_version_id']}/download", headers=h)
        ).content
        assert b"ftyp" in mp4_bytes[:32]

        # 使用 ffprobe 真实校验成片可解码且含视频流
        ffprobe = shutil.which("ffprobe")
        assert ffprobe is not None
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            f.write(mp4_bytes)
            f.flush()
            probe = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height", "-of", "csv=p=0", f.name],
                capture_output=True,
                text=True,
                check=True,
            )
            assert "h264,640,360" in probe.stdout


@pytest.mark.asyncio
async def test_ac06_mcp_registry_revocation_and_tenant_isolation(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        alice_h = await _auth(client, "mcp_alice")
        bob_h = await _auth(client, "mcp_bob")

        # 自动包含内置 Sculta 与 HyperFrames
        builtins = (await client.get("/api/v1/mcp/servers", headers=alice_h)).json()
        names = {s["name"] for s in builtins}
        assert "Sculta 3D Engine" in names and "HyperFrames Studio" in names

        # 添加第三方 MCP 并验证撤销后阻断调用
        added = (
            await client.post(
                "/api/v1/mcp/servers",
                headers=alice_h,
                json={"name": "External CRM MCP", "transport": "https://crm.example/mcp"},
            )
        ).json()
        srv_id = added["id"]
        assert (await client.post(f"/api/v1/mcp/servers/{srv_id}/invoke-check", headers=alice_h)).status_code == 200

        # Bob 跨租户不可访问或修改 Alice 的 MCP
        assert (await client.post(f"/api/v1/mcp/servers/{srv_id}/revoke", headers=bob_h)).status_code == 403

        # Alice 撤销后，后续调用立即被阻断 (403)
        revoked = (await client.post(f"/api/v1/mcp/servers/{srv_id}/revoke", headers=alice_h)).json()
        assert revoked["status"] == "revoked"
        assert (await client.post(f"/api/v1/mcp/servers/{srv_id}/invoke-check", headers=alice_h)).status_code == 403
