import asyncio
import base64
import secrets

import httpx
import pytest
from sqlalchemy import select

from veylo.api.app import create_app
from veylo.core.config import Settings
from veylo.domain.database import init_engine, create_all_tables, get_session_factory
from veylo.providers.llm import LLMResponse, OpenAICompatibleGateway


@pytest.fixture
async def site(tmp_path, monkeypatch):
    from veylo.api import identity
    cfg = Settings(
        _env_file=None, VEYLO_COMMERCIAL=True,
        VEYLO_DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path}/isolated.db",
        VEYLO_STORAGE_LOCAL_DIR=str(tmp_path / "files"),
        VEYLO_JWT_SECRET=secrets.token_hex(32),
        VEYLO_MASTER_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
        VEYLO_ADMIN_EMAIL="owner@example.org",
    )
    engine = init_engine(cfg.database_url)
    await create_all_tables(engine)
    box = {}
    monkeypatch.setattr(identity, "deliver", lambda settings, password, email, code: box.update({email: code}))
    def deny(*args, **kwargs):
        raise AssertionError("no network")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", deny)
    app = create_app(settings=cfg)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://local/api/v1/") as client:
        client.box = box
        client.headers["X-Reason"] = "test"
        client.cfg = cfg
        yield client
    await engine.dispose()


async def signup(site, name):
    email = name + "@example.org"
    assert (await site.post("auth/code", json=dict(email=email, purpose="register"))).is_success
    data = dict(email=email.upper(), username=name, password="example-test", code=site.box[email])
    result = await site.post("auth/register", json=data)
    assert result.is_success
    return {"Authorization": "Bearer " + result.json()["access_token"]}


async def test_identity(site):
    assert (await site.get("auth/options")).json()["verification_required"]
    email = "owner@example.org"
    bad = dict(email=email, username="owner", password="example-test")
    assert not (await site.post("auth/register", json=bad)).is_success
    owner = await signup(site, "owner")
    assert (await site.get("me", headers=owner)).json()["role"] == "admin"
    assert not (await site.post("auth/register", json={**bad, "code":site.box[email]})).is_success
    assert (await site.post("auth/login", json=dict(username=email, password="example-test"))).is_success
    await site.post("auth/code", json=dict(email=email, purpose="reset"))
    data = dict(email=email, password="replaced-test", code=site.box[email])
    assert (await site.post("auth/reset", json=data)).is_success
    assert not (await site.post("auth/reset", json=data)).is_success
    assert (await site.get("me", headers=owner)).status_code == 401


async def test_admin_and_redeem(site):
    owner = await signup(site, "owner")
    user = await signup(site, "alice")
    assert (await site.get("admin/overview", headers=user)).status_code == 403
    assert (await site.post("mcp/servers", headers=user, json={})).status_code in (403, 404)
    me = (await site.get("me", headers=user)).json()
    assert me["credits"] == 100
    path = f"admin/users/{me['id']}/adjust"
    change = dict(amount=-20, reason="correction", request_id=secrets.token_hex(16))
    assert (await site.post(path, headers=owner, json=change)).is_success
    await site.post(path, headers=owner, json=change)
    assert not (await site.post(path, headers=owner, json={**change,"amount":-99,"request_id":secrets.token_hex(16)})).is_success
    codes = await site.post("admin/codes", headers=owner, json=dict(amount=7,count=2,days=1))
    code = codes.json()["codes"][0]
    results = await asyncio.gather(*(site.post("credits/redeem", headers=user, json=dict(code=code)) for _ in range(2)))
    assert sum(r.is_success for r in results) == 1
    assert (await site.get("me", headers=user)).json()["credits"] == 87
    assert code not in (await site.get("admin/overview", headers=owner)).text
    assert (await site.post(f"admin/users/{me['id']}/status", headers=owner,
                            json=dict(active=False, reason="suspend"))).is_success
    assert (await site.get("me", headers=user)).status_code == 401


async def setup_model(site):
    owner = await signup(site, "owner")
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config.update(models=["gpt-4.1"], default_model="gpt-4.1",
                  prices={"gpt-4.1:input":1, "gpt-4.1:output":2, "automation":3},
                  tools=["automation"], max_output_tokens=64)
    assert (await site.put("admin/config", headers=owner, json=config)).is_success
    assert (await site.put("admin/keys/openai", headers=owner, json={"key":"platform-test"})).is_success
    return owner


async def test_sources_and_usage(site, monkeypatch):
    from veylo.domain.models import Credential
    owner = await setup_model(site)
    user = await signup(site, "alice")
    seen = []
    async def sample(self, **kwargs):
        seen.append(self.settings.openai_api_key)
        assert self.settings.output_limit == 64
        return LLMResponse(content="ok", model_used="gpt-4.1", prompt_tokens=120, completion_tokens=20)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    req = dict(goal="test", background=False)
    run = (await site.post("runs", headers=user, json=req)).json()
    assert run["status"] == "completed" and run["usage"][0]["amount"] == .16
    assert (await site.put("services/source", headers=user, json={"source":"personal"})).is_success
    assert (await site.post("runs", headers=user, json=req)).json()["status"] == "failed"
    assert (await site.put("services/keys/openai", headers=user, json=dict(key="alice-test"))).is_success
    async with get_session_factory()() as db:
        assert all("alice-test" not in r.ciphertext for r in await db.scalars(select(Credential)))
    assert "alice-test" not in (await site.get("services", headers=user)).text
    assert (await site.post("runs", headers=user, json=req)).json()["usage"][0]["amount"] == 0
    await site.delete("services/keys/openai", headers=user)
    assert (await site.post("runs", headers=user, json=req)).json()["status"] == "failed"
    assert (await site.get("me", headers=user)).json()["credits"] == 99.84
    assert seen == ["platform-test", "alice-test"]
    assert "platform-test" not in (await site.get("admin/overview", headers=owner)).text


async def test_review(site, monkeypatch):
    owner = await setup_model(site)
    calls = []
    async def unknown(self, **kwargs):
        calls.append(1)
        raise TimeoutError("private payload")
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", unknown)
    for _ in range(2):
        r = await site.post("runs", headers=owner, json=dict(goal="test", background=False))
        assert "private payload" not in r.text and r.json()["status"] == "failed"
    assert len(calls) == 1
    pending = (await site.get("admin/overview", headers=owner)).json()["reviews"]
    assert len(pending) == 1
    url = "admin/reviews/" + pending[0]["id"]
    body = dict(reason="confirmed", input_tokens=100, output_tokens=30)
    assert (await site.post(url, headers=owner, json=body)).is_success
    assert not (await site.post(url, headers=owner, json=body)).is_success
    me = (await site.get("me", headers=owner)).json()
    assert me["held_credits"] == 0 and me["credits"] == 99.84


async def test_automation_snapshot(site, monkeypatch):
    owner = await setup_model(site)
    seen = []
    async def sample(self, **kwargs):
        seen.append(self.settings.openai_api_key)
        return LLMResponse(content="done", model_used="gpt-4.1", prompt_tokens=100)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    await site.put("services/keys/openai", headers=owner, json=dict(key="personal-test"))
    schedule = await site.post("automations", headers=owner, json=dict(name="morning",
            instruction="report", source="personal"))
    path = "automations/" + schedule.json()["id"] + "/trigger"
    data = dict(scheduled_at_iso="2026-12-18T12:00:00Z")
    assert (await site.post(path, headers=owner, json=data)).json()["status"] == "completed"
    assert (await site.post(path, headers=owner, json=data)).json()["is_duplicate"]
    await site.delete("services/keys/openai", headers=owner)
    data.update(scheduled_at_iso="2026-12-19T12:00:00Z")
    assert (await site.post(path, headers=owner, json=data)).json()["status"] == "failed"
    assert seen == ["personal-test"]
    me = (await site.get("me", headers=owner)).json()
    assert me["held_credits"] == 0 and me["credits"] == 97


async def test_storage(site):
    from veylo.core.storage import CosStorage
    from veylo.domain.assets import AssetService, AssetAccessDeniedError
    from veylo.domain.models import AssetVersion
    user = await signup(site, "alice")
    uid = (await site.get("me", headers=user)).json()["id"]
    class Bucket:
        def put_object(self, **kwargs):
            assert kwargs["ACL"] == "private"
            assert kwargs["Key"].startswith("veylo/local/" + uid + "/")
            self.data = kwargs["Body"]
    bucket = Bucket()
    cfg = site.cfg.model_copy(update=dict(target="local", cos_bucket="isolated"))
    store = AssetService(CosStorage(cfg, client=bucket), cfg)
    async with get_session_factory()() as db:
        args = dict(user_id=uid, name="example", kind="text", mime_type="text/plain", data=b"ok")
        _, version = await store.create_asset(db, **args)
        await db.commit()
        assert bucket.data == b"ok"
        with pytest.raises(AssetAccessDeniedError):
            await store.get_version_bytes(db, user_id="other", version_id=version.id)
        version.object_key = version.object_key.replace("/local/", "/tencent-cloud/")
        with pytest.raises(AssetAccessDeniedError):
            await store.get_version_bytes(db, user_id=uid, version_id=version.id)
        def fail(**kwargs):
            raise OSError("private")
        bucket.put_object = fail
        with pytest.raises(RuntimeError, match="存储"):
            await store.create_asset(db, **args)
        await db.rollback()
        assert len(list(await db.scalars(select(AssetVersion)))) == 1


def test_production_and_offline_schema():
    from veylo.domain.schema import offline_sql
    sql = offline_sql()
    assert "CREATE TABLE IF NOT EXISTS usage_records" in sql
    assert "ALTER TABLE credit_accounts ALTER COLUMN balance TYPE NUMERIC" in sql
    assert "DROP TABLE" not in sql
    with pytest.raises(RuntimeError):
        create_app(settings=Settings(VEYLO_ENV="production", VEYLO_JWT_SECRET=secrets.token_hex(32)))


def test_migration_has_no_unrelated_message_columns():
    from veylo.domain.models import ConversationMessage
    assert not {"verified", "token_version"}.intersection(ConversationMessage.__table__.columns.keys())


async def test_revocation_after_reserve(site, monkeypatch):
    from veylo.domain import metering
    owner = await setup_model(site)
    reserve = metering.reserve
    seen = []
    async def race(*args, **kwargs):
        entry = await reserve(*args, **kwargs)
        assert (await site.delete("admin/keys/openai", headers=owner)).is_success
        return entry
    async def sample(*args, **kwargs):
        seen.append(True)
        return LLMResponse(content="ok", model_used="gpt-4.1")
    monkeypatch.setattr(metering, "reserve", race)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    result = await site.post("runs", headers=owner, json=dict(goal="test", background=False))
    assert not seen
    assert result.json()["status"] == "failed"
    assert (await site.get("me", headers=owner)).json()["held_credits"] == 0


async def test_interrupted_and_expired(site):
    from datetime import datetime, timedelta, timezone
    from veylo.domain.models import AgentRun, Usage, Conversation
    from veylo.domain.metering import sweep, reserve
    owner = await setup_model(site)
    uid = (await site.get("me", headers=owner)).json()["id"]
    async with get_session_factory()() as db:
        conv = Conversation(user_id=uid)
        db.add(conv)
        await db.flush()
        old = datetime.now(timezone.utc)-timedelta(hours=25)
        run = AgentRun(user_id=uid, conversation_id=conv.id, status="running", goal="old", updated_at=old)
        db.add(run)
        await db.flush()
        u = await reserve(db, uid, run.id, "test", "platform", {"maximum":1}, 2)
        u.created_at = old
        await db.commit()
        await sweep(db)
        await db.refresh(run)
        assert run.status == "failed"
        await db.refresh(u)
        assert u.state == "released"
    assert (await site.get("me", headers=owner)).json()["credits"] == 100


async def test_automation_approval_is_closed(site, monkeypatch):
    from veylo.providers.llm import LLMToolCall
    from veylo.domain.models import ApprovalRequest, RunEvent
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config["tools"].append("image")
    config["prices"]["image"] = 2
    assert (await site.put("admin/config", headers=owner, json=config)).is_success
    async def sample(*args, **kwargs):
        return LLMResponse(model_used="gpt-4.1", tool_calls=[LLMToolCall("img", "image_generate", {"prompt":"a"})])
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    schedule = await site.post("automations", headers=owner, json=dict(name="daily", instruction="draw"))
    path = "automations/" + schedule.json()["id"] + "/trigger"
    data = dict(scheduled_at_iso="2026-12-18T12:00:00Z")
    assert (await site.post(path, headers=owner, json=data)).json()["status"] == "failed"
    async with get_session_factory()() as db:
        approvals = list(await db.scalars(select(ApprovalRequest)))
        assert len(approvals) == 1 and approvals[0].status != "pending"
        assert not await db.scalar(select(RunEvent.id).where(RunEvent.event_type == "approval.required"))
    assert (await site.get("me", headers=owner)).json()["held_credits"] == 0


async def test_admin_reason_and_attachments(site):
    owner = await setup_model(site)
    assert (await site.post("admin/codes", headers={**owner,"X-Reason":""},
                            json=dict(amount=10, count=1, days=1))).status_code == 422
    res = await site.post("assets/upload", headers=owner, files={"file":("f.txt", b"ok","text/plain")})
    vid = res.json()["version_id"]
    assert (await site.post("runs", headers=owner, json=dict(
        goal="test", attached_version_ids=[vid,vid], background=False))).status_code == 422


async def test_tool_unknown_and_rounding(site, monkeypatch):
    from veylo.providers.llm import LLMToolCall
    from veylo.tools.builtin import WebSearchTool
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config.update(tools=["search"], prices={"gpt-4.1:input":.000001,"gpt-4.1:output":0,"search":2})
    assert (await site.put("admin/config", headers=owner, json=config)).is_success
    assert (await site.put("admin/keys/bocha", headers=owner, json={"key":"example"})).is_success
    calls = []
    async def sample(self, **kwargs):
        calls.append(1)
        return LLMResponse(model_used="gpt-4.1", content="end", prompt_tokens=400,
            tool_calls=([LLMToolCall("a", "math_compute", {"expression":"1+1"})] if len(calls)==1 else
                        [LLMToolCall("b", "web_search", {"query":"example"})]))
    async def disconnected(*args, **kwargs):
        raise httpx.ReadError("interrupted")
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    monkeypatch.setattr(WebSearchTool, "execute", disconnected)
    run = (await site.post("runs", headers=owner, json=dict(goal="test", background=False))).json()
    assert len(calls) == 2
    assert run["status"] == "failed" and run["usage"][-1]["state"] == "review"
    me = (await site.get("me", headers=owner)).json()
    assert me["held_credits"] == 2 and me["credits"] == 97.999999


async def test_unavailable_media_and_gateway_timeout(site, monkeypatch):
    from veylo.core import sandbox
    from veylo.providers.llm import LLMToolCall
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config["tools"] = ["sculta", "search"]
    config["prices"].update(sculta=2, search=3)
    assert (await site.put("admin/config", headers=owner, json=config)).is_success
    await site.put("admin/keys/bocha", headers=owner, json=dict(key="mock"))
    monkeypatch.setattr(sandbox, "available", lambda tool: False)
    assert "sculta" not in (await site.get("services", headers=owner)).json()["tools"]
    answers = []
    async def gateway(self, request):
        return httpx.Response(504, request=request)
    async def sample(*args, **kwargs):
        answers.append(True)
        return LLMResponse(model_used="gpt-4.1", tool_calls=[LLMToolCall("s","web_search",{"query":"test"})])
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", gateway)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    run = (await site.post("runs", headers=owner, json=dict(goal="search",background=False))).json()
    assert len(answers) == 1 and run["usage"][-1]["state"] == "review"


async def test_approved_mail_host_change(site, monkeypatch):
    from veylo.api import identity
    owner = await setup_model(site)
    await site.put("admin/keys/smtp", headers=owner, json=dict(key="pre-rotation"))
    site.cfg.mail_host = "new.example.org"
    site.cfg.mail_password = "deployment"
    sent = []
    monkeypatch.setattr(identity, "deliver", lambda cfg, pwd, *args: sent.append(
        (cfg.mail_host, pwd == "deployment")))
    assert (await site.post("auth/code", json=dict(email="new@example.org", purpose="register"))).is_success
    assert sent == [("new.example.org", True)]
    assert (await site.get("admin/overview", headers=owner)).json()["config"]["mail_host"] == "new.example.org"


async def test_rejected_codes_limit_and_gift_change(site):
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config.update(gift=17)
    await site.put("admin/config", headers=owner, json=config)
    bob = await signup(site, "bob")
    assert (await site.get("me", headers=owner)).json()["credits"] == 100
    assert (await site.get("me", headers=bob)).json()["credits"] == 17
    mail = dict(email="new@example.org", purpose="register")
    assert (await site.post("auth/code", json=mail)).is_success
    assert (await site.post("auth/code", json=mail)).status_code == 429
    registration = dict(email=mail["email"], username="new", password="test-only")
    for _ in range(5):
        assert (await site.post("auth/register", json={**registration, "code":"invalid"})).status_code == 400
    assert (await site.post("auth/register", json={**registration, "code":site.box[mail["email"]]})).status_code == 400
    config.update(registration_open=False)
    await site.put("admin/config", headers=owner, json=config)
    assert (await site.post("auth/code", json=mail)).status_code == 403


async def test_revoked_expired_and_unpriced(site, monkeypatch):
    from datetime import datetime, timezone, timedelta
    from veylo.domain.models import Voucher
    from veylo.api.operations import fingerprint
    owner = await setup_model(site)
    codes = (await site.post("admin/codes", headers=owner, json=dict(count=2, amount=3, days=1))).json()["codes"]
    async with get_session_factory()() as db:
        a = await db.scalar(select(Voucher).where(Voucher.digest == fingerprint(codes[0])))
        b = await db.scalar(select(Voucher).where(Voucher.digest == fingerprint(codes[1])))
        b.expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
        await db.commit()
    assert (await site.post(f"admin/codes/{a.id}/revoke", headers=owner)).is_success
    for code in codes:
        assert (await site.post("credits/redeem", headers=owner, json=dict(code=code))).status_code == 409
    calls = []
    async def sample(*args, **kwargs):
        calls.append(True)
        return LLMResponse(content="test")
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    for rates in ({"gpt-4.1:input":1},{"gpt-4.1:input":100000,"gpt-4.1:output":1}):
        config.update(prices=rates)
        assert (await site.put("admin/config", headers=owner, json=config)).is_success
        run = await site.post("runs", headers=owner, json=dict(goal="example", background=False))
        assert run.json()["status"] == "failed"
    assert not calls and (await site.get("me", headers=owner)).json()["credits"] == 100


async def test_frozen_price_and_approval(site, monkeypatch):
    from veylo.providers.llm import LLMToolCall
    from veylo.tools.builtin import RealImageGenerateTool
    from veylo.tools.base import ToolResult
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config["tools"].append("image")
    config["prices"]["image"] = 4
    await site.put("admin/config", headers=owner, json=config)
    await site.put("admin/keys/openai", headers=owner, json=dict(key="test"))
    seen = []
    async def sample(self, **kwargs):
        seen.append(self.settings.openai_api_key)
        if len(seen) == 1:
            return LLMResponse(model_used="gpt-4.1", prompt_tokens=100, tool_calls=[
                LLMToolCall("draw", "image_generate", {"prompt":"example"})])
        return LLMResponse(model_used="gpt-4.1", prompt_tokens=100, content="done")
    async def image(self, ctx, arguments):
        _, version = await ctx.asset_service.create_asset(ctx.db, user_id=ctx.user_id,
            name="fake", kind="image", mime_type="image/png", data=b"test")
        return ToolResult(ok=True, output="ok", created_asset_version_id=version.id)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    monkeypatch.setattr(RealImageGenerateTool, "execute", image)
    run = (await site.post("runs", headers=owner, json=dict(goal="draw",background=False))).json()
    assert run["approvals"][0]["estimated_credits"] == 4
    url = "approvals/" + run["approvals"][0]["id"] + "/decision"
    config["prices"].update(image=20)
    config["prices"]["gpt-4.1:input"] = 2
    assert (await site.put("admin/config", headers=owner, json=config)).is_success
    await site.put("services/source", headers=owner, json=dict(source="personal"))
    response = await site.post(url, headers=owner, json=dict(decision="approved"))
    assert response.json()["status"] == "completed"
    assert (await site.post(url, headers=owner, json=dict(decision="approved"))).status_code == 409
    assert seen == ["test","test"]
    me = (await site.get("me", headers=owner)).json()
    assert me["held_credits"] == 0 and me["credits"] == 95.8


async def test_image_unknown_after_approval(site, monkeypatch):
    from veylo.providers.llm import LLMToolCall
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config["tools"].append("image")
    config["prices"]["image"] = 4
    await site.put("admin/config", headers=owner, json=config)
    calls = []
    async def gateway(self, request):
        calls.append("image")
        return httpx.Response(504, request=request)
    async def sample(*args, **kwargs):
        calls.append("model")
        return LLMResponse(model_used="gpt-4.1", tool_calls=[LLMToolCall("img","image_generate",{"prompt":"test"})])
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", gateway)
    monkeypatch.setattr(OpenAICompatibleGateway, "sample", sample)
    run = (await site.post("runs", headers=owner, json=dict(goal="image",background=False))).json()
    url = "approvals/" + run["approvals"][0]["id"] + "/decision"
    result = (await site.post(url, headers=owner, json=dict(decision="approved"))).json()
    assert result["status"] == "failed" and result["usage"][-1]["state"] == "review"
    assert calls == ["model","image"]
    assert (await site.get("me", headers=owner)).json()["held_credits"] == 4


async def test_isolated_media_fee_and_failure(site, monkeypatch):
    from veylo.core import sandbox
    from veylo.api import studio_routes
    from veylo.mcp.builtin_engines import ScultaRealResult
    owner = await setup_model(site)
    config = (await site.get("admin/overview", headers=owner)).json()["config"]
    config["tools"].append("sculta")
    config["prices"]["sculta"] = 1.5
    await site.put("admin/config", headers=owner, json=config)
    await site.put("services/source", headers=owner, json=dict(source="personal"))
    monkeypatch.setattr(sandbox, "available", lambda tool: True)
    seen = []
    def engine(**args):
        seen.append(args["sandbox"])
        if len(seen) > 1:
            raise RuntimeError("隔离不可用")
        return ScultaRealResult(b"example", None, "mock", "test")
    monkeypatch.setattr(studio_routes, "run_real_sculta_eval", engine)
    assert (await site.post("sculta/model", headers=owner, json={})).is_success
    assert not (await site.post("sculta/model", headers=owner, json={})).is_success
    assert seen == [True, True]
    me = (await site.get("me", headers=owner)).json()
    assert me["credits"] == 98.5 and me["held_credits"] == 0
