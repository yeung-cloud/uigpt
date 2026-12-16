from pathlib import Path

import httpx
import pytest

from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.core.storage import LocalObjectStorage
from veylo.domain.billing import BillingService
from veylo.domain.database import create_all_tables, get_session_factory, init_engine
from veylo.providers.llm import LLMProvider, LLMResponse


class DummyLLM(LLMProvider):
    async def sample(self, *, messages, tools, model_preference, requires_vision=False) -> LLMResponse:
        return LLMResponse(content="ok", model_used="gpt-4.1")


async def _make_client(tmp_path: Path):
    db_path = tmp_path / "sec_reg.db"
    settings = Settings(
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{db_path}",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        VEYLO_JWT_SECRET="security-regression-secret-32bytes!!",
        VEYLO_INITIAL_CREDITS=1000,
    )
    engine = init_engine(settings.database_url)
    await create_all_tables(engine)
    app = create_app(
        settings=settings,
        llm_provider=DummyLLM(),
        storage=LocalObjectStorage(tmp_path / "storage"),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def _auth(client: httpx.AsyncClient, username: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@veylo.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


@pytest.mark.asyncio
async def test_billing_atomic_release_no_double_refund_and_cross_user_key_rejected(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        _ah, alice_id = await _auth(client, "bill_alice")
        _bh, bob_id = await _auth(client, "bill_bob")

        async with get_session_factory()() as db:
            await BillingService.hold(
                db, user_id=alice_id, idempotency_key="k_atomic_1", action="hold", amount=100
            )
            await db.commit()

            # Bob cannot reuse Alice's idempotency_key
            with pytest.raises(PermissionError):
                await BillingService.hold(
                    db, user_id=bob_id, idempotency_key="k_atomic_1", action="steal", amount=100
                )

            # Calling release twice must refund only once (balance stays 1000, not 1100)
            await BillingService.release(db, idempotency_key="k_atomic_1")
            await BillingService.release(db, idempotency_key="k_atomic_1")
            await db.commit()
            acct = await BillingService.get_or_create_account(db, alice_id)
            assert acct.balance == 1000
            assert acct.held == 0


@pytest.mark.asyncio
async def test_cross_tenant_reference_asset_and_mismatched_asset_id_blocked(tmp_path: Path):
    client = await _make_client(tmp_path)
    async with client:
        alice_h, _ = await _auth(client, "iso_alice")
        bob_h, _ = await _auth(client, "iso_bob")

        alice_up = (
            await client.post(
                "/api/v1/assets/upload?kind=image",
                headers=alice_h,
                files={"file": ("a.png", b"alice", "image/png")},
            )
        ).json()
        bob_up = (
            await client.post(
                "/api/v1/assets/upload?kind=image",
                headers=bob_h,
                files={"file": ("b.png", b"bob", "image/png")},
            )
        ).json()

        # 1) Bob cannot bind Alice's reference_asset_version_id when creating a video project
        vp_resp = await client.post(
            "/api/v1/video-projects",
            headers=bob_h,
            json={
                "title": "Bob偷引用",
                "shots": [{"title": "s1", "reference_asset_version_id": alice_up["version_id"]}],
            },
        )
        assert vp_resp.status_code == 403

        # 2) Bob cannot mix Alice's asset_id with Bob's own asset_version_id in canvas node
        canvas_id = (await client.post("/api/v1/canvases", headers=bob_h, json={"title": "Bob画布"})).json()["id"]
        node_resp = await client.post(
            f"/api/v1/canvases/{canvas_id}/nodes",
            headers=bob_h,
            json={
                "asset_id": alice_up["asset_id"],
                "asset_version_id": bob_up["version_id"],
                "title": "跨租户伪造节点",
            },
        )
        assert node_resp.status_code == 403


@pytest.mark.asyncio
async def test_svg_xss_escaped_and_prod_default_jwt_rejected(tmp_path: Path):
    # Production env with default jwt secret must fail fast
    with pytest.raises(RuntimeError):
        create_app(
            settings=Settings(
                VEYLO_ENV="production",
                VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path / 'p.db'}",
                VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "s"),
            )
        )

    # ChartGenerateTool escapes XML/XSS payload
    from veylo.tools.builtin import ChartGenerateTool
    from veylo.tools.base import ToolContext
    from veylo.domain.assets import AssetService
    import asyncio

    client = await _make_client(tmp_path)
    async with client:
        h, uid = await _auth(client, "xss_user")
        async with get_session_factory()() as db:
            asset_svc = AssetService(LocalObjectStorage(tmp_path / "storage"))
            tool = ChartGenerateTool()
            res = await tool.execute(
                ToolContext(
                    db=db,
                    asset_service=asset_svc,
                    user_id=uid,
                    run_id="r1",
                    call_id="c1",
                    cancel_event=asyncio.Event(),
                ),
                {
                    "title": "<script>alert(1)</script>",
                    "labels": ["<b>A</b>"],
                    "values": [10],
                },
            )
            await db.commit()
            assert res.ok
            dl = (
                await client.get(
                    f"/api/v1/assets/versions/{res.created_asset_version_id}/download",
                    headers=h,
                )
            ).text
            assert "<script>" not in dl
            assert "&lt;script&gt;alert(1)&lt;/script&gt;" in dl
