import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from urllib.parse import unquote
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from veylo.agent.memory_pipeline import redact_secrets
from veylo.api.identity import is_admin, throttle, normalize
from veylo.core import sandbox
from veylo.core.security import get_current_user
from veylo.domain.commerce import Policy, audit, policy, snapshot, providers, set_key, permitted
from veylo.domain.database import get_db
from veylo.domain.models import (
    AgentRun, Audit, CreditAccount, CreditLedger, Operation, Usage, User, Voucher,
)
from veylo.providers.llm import MODEL_CATALOG


class Source(BaseModel):
    source: Literal["platform", "personal"]


class Key(BaseModel):
    key: str = Field(min_length=1, max_length=4096, pattern=r"^\S+$")


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=200, pattern=r"\S")


class Status(Reason):
    active: bool


class Adjustment(Reason):
    amount: Decimal = Field(max_digits=15, decimal_places=6, ge=-1000000, le=1000000)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")


class Batch(BaseModel):
    count: int = Field(ge=1, le=500)
    amount: Decimal = Field(max_digits=15, decimal_places=6, gt=0, le=1000000)
    days: int = Field(ge=1, le=3650)


class Redeem(BaseModel):
    code: str = Field(min_length=1, max_length=128)


class Review(Reason):
    input_tokens: int = Field(ge=0, le=100000000)
    output_tokens: int = Field(ge=0, le=100000000)


async def administrator(user=Depends(get_current_user), db=Depends(get_db)):
    if not await is_admin(db, user):
        raise HTTPException(403, "需要管理员权限")
    return user


def fingerprint(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


async def change(db, uid, amount, key, action):
    # Claim a unique entry before moving the balance. Any error rolls back both.
    db.add(CreditLedger(user_id=uid, action=action, idempotency_key=key, amount=abs(amount),
                        state="credited" if amount > 0 else "debited"))
    await db.flush()
    after = await db.scalar(update(CreditAccount).where(
        CreditAccount.user_id == uid, CreditAccount.balance + amount >= 0
    ).values(balance=CreditAccount.balance + amount).returning(CreditAccount.balance))
    if after is None:
        raise HTTPException(409, "余额不足或账号不存在")
    return dict(before=str(after-amount), after=str(after))


def reason(request: Request):
    value = unquote(request.headers.get("X-Reason", "")).strip()
    if not 1 <= len(value) <= 200:
        raise HTTPException(422, "请填写操作原因")
    return redact_secrets(value)


def operations_router(cfg):
    router = APIRouter(prefix="/api/v1")
    admin = Depends(administrator)
    current = Depends(get_current_user)
    session = Depends(get_db)

    @router.get("/models")
    async def models(user=current, db=session):
        plan = await snapshot(db, cfg)
        keys = await providers(db, user.id if user.source == "personal" else "platform")
        enabled = [m for m in plan["models"] if MODEL_CATALOG[m].provider in keys
                   and permitted(m, plan, user.source)]
        result = []
        for name in ["auto", *plan["models"]]:
            cap = MODEL_CATALOG.get(name)
            ok = name in enabled if cap else bool(enabled)
            result.append(dict(id=name, label=name if cap else "智能调度 (Auto)",
                               provider=cap.provider if cap else "Veylo Router",
                               supports_vision=cap.supports_vision if cap else True,
                               available=ok, unavailable_reason=None if ok else "缺少密钥或模型未定价"))
        return result

    @router.get("/services")
    async def services(user=current, db=session):
        plan = await snapshot(db, cfg)
        plan["tools"] = [name for name in plan["tools"] if name not in ("sculta", "video") or sandbox.available(name)]
        return dict(source=user.source, keys=await providers(db, user.id),
                    **{k: plan[k] for k in ("prices", "models", "tools")})

    @router.put("/services/source")
    async def source(req: Source, user=current, db=session):
        user.source = req.source
        await db.commit()
        return {"ok": True}

    async def save(db, user, owner, provider, key, why="个人密钥管理"):
        before = await set_key(db, cfg, owner, provider, key)
        audit(db, user.id, "credential.set" if key else "credential.delete",
              reason=why, owner=owner, provider=provider, before=before, after=bool(key))
        await db.commit()
        return {"ok": True}

    @router.put("/services/keys/{provider}")
    async def put_key(provider: str, req: Key, user=current, db=session):
        return await save(db, user, user.id, provider, req.key)

    @router.delete("/services/keys/{provider}")
    async def delete_key(provider: str, user=current, db=session):
        return await save(db, user, user.id, provider, None)

    @router.put("/admin/keys/{provider}")
    async def put_platform(provider: str, req: Key, user=admin, db=session, why=Depends(reason)):
        return await save(db, user, "platform", provider, req.key, why)

    @router.delete("/admin/keys/{provider}")
    async def delete_platform(provider: str, user=admin, db=session, why=Depends(reason)):
        return await save(db, user, "platform", provider, None, why)

    @router.put("/admin/config")
    async def config(req: Policy, user=admin, db=session, why=Depends(reason)):
        if req.mail_host != cfg.mail_host:
            raise HTTPException(422, "邮件地址必须在部署时批准")
        if req.mail_from:
            normalize(req.mail_from)
        row = await db.get(Operation, "policy", with_for_update=True)
        old, version = await policy(db, cfg)
        if not row:
            row = Operation(id="policy")
            db.add(row)
        row.value, row.version = req.model_dump(), version + 1
        def masked(p):
            return dict(p.model_dump(exclude={"mail_user", "mail_from"}),
                        mail_user_set=bool(p.mail_user), mail_from_set=bool(p.mail_from))
        audit(db, user.id, "config.update", reason=why, before=masked(old), after=masked(req), version=row.version)
        await db.commit()
        return {"ok": True}

    @router.post("/admin/users/{uid}/status")
    async def status(uid: str, req: Status, user=admin, db=session):
        target = await db.get(User, uid, with_for_update=True)
        if not target or target.id == user.id:
            raise HTTPException(403, "无法操作此账号")
        audit(db, user.id, "user.status", target=uid, reason=redact_secrets(req.reason),
              before=target.is_active, after=req.active)
        target.is_active = req.active
        if not req.active:
            target.token_version += 1
        await db.commit()
        return {"ok": True}

    @router.post("/admin/users/{uid}/adjust")
    async def adjust(uid: str, req: Adjustment, user=admin, db=session):
        if not req.amount:
            raise HTTPException(422, "调整金额不能为零")
        values = await change(db, uid, req.amount, "adjust:" + req.request_id, "管理员调账")
        audit(db, user.id, "credits.adjust", target=uid, reason=redact_secrets(req.reason), **values)
        await db.commit()
        return {"ok": True}

    @router.post("/admin/codes")
    async def issue(req: Batch, user=admin, db=session, why=Depends(reason)):
        batch = uuid4().hex
        codes = [secrets.token_urlsafe(24) for _ in range(req.count)]
        expiry = datetime.now(timezone.utc) + timedelta(days=req.days)
        db.add_all(Voucher(batch=batch, digest=fingerprint(code), amount=req.amount,
                           expires_at=expiry) for code in codes)
        audit(db, user.id, "codes.issue", reason=why, before=0, after=req.count, batch=batch, count=req.count,
              amount=str(req.amount), days=req.days)
        await db.commit()
        return {"batch": batch, "codes": codes}

    @router.post("/admin/codes/{cid}/revoke")
    async def revoke(cid: str, user=admin, db=session, why=Depends(reason)):
        result = await db.execute(update(Voucher).where(
            Voucher.id == cid, Voucher.state == "available", Voucher.expires_at > datetime.now(timezone.utc)
        ).values(state="revoked"))
        if not result.rowcount:
            raise HTTPException(409, "兑换码不可作废")
        audit(db, user.id, "codes.revoke", reason=why, target=cid, before="available", after="revoked")
        await db.commit()
        return {"ok": True}

    @router.post("/credits/redeem")
    async def redeem(req: Redeem, user=current, db=session):
        await throttle(db, cfg, "redeem/" + user.id, 60, 15)
        await db.commit()
        now = datetime.now(timezone.utc)
        row = (await db.execute(update(Voucher).where(
            Voucher.digest == fingerprint(req.code), Voucher.state == "available", Voucher.expires_at > now
        ).values(state="redeemed", redeemed_at=now, redeemed_by=user.id)
            .returning(Voucher.id, Voucher.amount))).one_or_none()
        if not row:
            raise HTTPException(409, "兑换码无效或已使用")
        values = await change(db, user.id, row.amount, "redeem:" + row.id, "兑换码充值")
        audit(db, user.id, "codes.redeem", target=row.id, **values)
        await db.commit()
        return {"amount": float(row.amount)}

    @router.post("/admin/reviews/{uid}")
    async def review(uid: str, req: Review, user=admin, db=session):
        from veylo.domain.metering import reconcile
        await reconcile(db, uid, req.input_tokens, req.output_tokens, user.id, redact_secrets(req.reason))
        await db.commit()
        return {"ok": True}

    @router.get("/admin/overview")
    async def overview(user=admin, db=session):
        now = datetime.now(timezone.utc)
        users = (await db.execute(select(User, CreditAccount).outerjoin(CreditAccount))).all()
        vouchers = await db.scalars(select(Voucher).order_by(Voucher.expires_at.desc()))
        logs = await db.scalars(select(Audit).order_by(Audit.created_at.desc()).limit(200))
        reviews = await db.scalars(select(Usage).where(Usage.state == "review"))
        inputs, outputs = (await db.execute(select(func.sum(Usage.input_tokens),
                                                  func.sum(Usage.output_tokens)))).one()
        spent = await db.scalar(select(func.sum(CreditLedger.amount)).where(CreditLedger.state == "settled"))
        return dict(
            config=(await policy(db, cfg))[0].model_dump(), keys=await providers(db, "platform", cfg),
            catalog=list(MODEL_CATALOG),
            stats=dict(runs=await db.scalar(select(func.count()).select_from(AgentRun)),
                       input_tokens=inputs or 0, output_tokens=outputs or 0, spent=float(spent or 0)),
            users=[dict(id=u.id, username=u.username, email=u.email, is_active=u.is_active,
                        role="admin" if u.id == user.id else "user", credits=float(a.balance if a else 0),
                        held_credits=float(a.held if a else 0)) for u, a in users],
            codes=[dict(id=v.id, batch=v.batch, expires_at=v.expires_at.replace(tzinfo=timezone.utc),
                        redeemed_by=v.redeemed_by, amount=float(v.amount),
                        state="expired" if v.state == "available" and
                        v.expires_at.replace(tzinfo=timezone.utc) <= now else v.state) for v in vouchers],
            reviews=[dict(id=r.id, user_id=r.user_id, model=r.model, amount=float(r.reserved),
                          created_at=r.created_at) for r in reviews],
            audit=[dict(actor_id=a.actor_id, action=a.action, detail=a.detail, created_at=a.created_at)
                   for a in logs])
    return router
