import asyncio
import hashlib
import hmac
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func

from veylo.core.security import create_access_token, get_current_user, hash_password, verify_password
from veylo.domain.billing import BillingService
from veylo.domain.commerce import audit, policy, secret
from veylo.domain.database import get_db
from veylo.domain.models import Challenge, CreditLedger, User, Operation


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=72)


class Register(Login):
    username: str = Field(min_length=2, max_length=64)
    email: str = Field(max_length=128)
    password: str = Field(min_length=6, max_length=72)
    code: str = ""


class Code(BaseModel):
    email: str = Field(max_length=128)
    purpose: Literal["register", "reset"]


class Reset(BaseModel):
    email: str = Field(max_length=128)
    code: str
    password: str = Field(min_length=8, max_length=72)


def normalize(value):
    email = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9._+%-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", email):
        raise HTTPException(422, "请输入有效邮箱")
    return email


def deliver(settings, password, email, code):
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.mail_from, email, "Veylo 验证码"
    message.set_content(f"你的验证码为 {code}，10 分钟内有效。请勿转发。")
    ctx = ssl.create_default_context()
    host = settings.mail_host
    if not host or not password:
        raise RuntimeError()
    with (smtplib.SMTP_SSL(host, 465, timeout=10, context=ctx) if settings.mail_port == 465
          else smtplib.SMTP(host, 587, timeout=10)) as smtp:
        if settings.mail_port == 587:
            smtp.starttls(context=ctx)
        smtp.login(settings.mail_user, password)
        smtp.send_message(message)


def digest(cfg, text):
    return hmac.new(cfg.jwt_secret.encode(), text.encode(), hashlib.sha256).hexdigest()


async def throttle(db, cfg, name, seconds, maximum):
    identifier = digest(cfg, name)
    now = int(time.time())
    row = await db.get(Challenge, identifier, with_for_update=True)
    if not row:
        db.add(Challenge(id=identifier, expires=now+seconds, count=1))
        await db.flush()
    elif row.expires <= now:
        row.count, row.expires = 1, now + seconds
    elif row.count >= maximum:
        raise HTTPException(429, "请求过于频繁，请稍后再试")
    else:
        row.count += 1


async def consume(db, cfg, email, purpose, code, request):
    await throttle(db, cfg, "verify/" + request.client.host, 600, 60)
    identifier = digest(cfg, purpose + "/" + email)
    row = await db.get(Challenge, identifier, with_for_update=True)
    if (not row or row.count >= 5 or row.expires <= time.time()
            or not hmac.compare_digest(row.digest, digest(cfg, identifier + code))):
        if row:
            row.count += 1
        await db.commit()
        raise HTTPException(400, "验证码无效或已过期")
    await db.delete(row)


async def is_admin(db, user):
    binding = await db.get(Operation, "administrator")
    return bool(user.verified and user.is_active and user.role == "admin"
                and binding and binding.value["user_id"] == user.id)


def identity_router(cfg):
    router = APIRouter(prefix="/api/v1")

    @router.get("/auth/options")
    async def options(db=Depends(get_db)):
        return dict(verification_required=cfg.commercial,
                    registration_open=not cfg.commercial or (await policy(db, cfg))[0].registration_open)

    @router.post("/auth/code")
    async def send_code(req: Code, request: Request, db=Depends(get_db)):
        if not cfg.commercial:
            raise HTTPException(404)
        p, _ = await policy(db, cfg)
        if req.purpose == "register" and not p.registration_open:
            raise HTTPException(403, "注册已关闭")
        email = normalize(req.email)
        await throttle(db, cfg, "send/" + request.client.host, 3600, 40)
        await throttle(db, cfg, "mail/" + email, 3600, 8)
        await throttle(db, cfg, "cooldown/" + req.purpose + email, 60, 1)
        identifier = digest(cfg, req.purpose + "/" + email)
        code = f"{secrets.randbelow(1000000):06}"
        await db.merge(Challenge(id=identifier, digest=digest(cfg, identifier + code),
                                 expires=int(time.time()) + 600, count=0))
        if p.mail_host != cfg.mail_host:
            raise HTTPException(503, "邮件配置已更新，请稍后重试")
        password = await secret(db, cfg, "platform", "smtp") or cfg.mail_password
        await db.commit()
        try:
            await asyncio.to_thread(deliver, p, password, email, code)
        except Exception:
            raise HTTPException(503, "邮件暂时无法送达") from None
        return {"ok": True}

    @router.get("/me")
    async def profile(user=Depends(get_current_user), db=Depends(get_db)):
        account = await BillingService.get_or_create_account(db, user.id, 0)
        return dict(id=user.id, username=user.username, email=user.email, credits=float(account.balance),
                    held_credits=float(account.held), memory_enabled=user.memory_enabled,
                    role="admin" if await is_admin(db, user) else "user",
                    source=user.source, commercial=cfg.commercial)

    async def session(db, user):
        result = await profile(user, db)
        await db.commit()
        return dict(user=result, token_type="bearer",
                    access_token=create_access_token(user.id, user.username, cfg, user.token_version))

    @router.post("/auth/register")
    async def register(req: Register, request: Request, db=Depends(get_db)):
        email = normalize(req.email)
        name = req.username.strip()
        if len(name) < 2 or "@" in name:
            raise HTTPException(422, "用户名无效")
        gift = cfg.initial_credits
        if cfg.commercial:
            p, _ = await policy(db, cfg)
            if not p.registration_open:
                raise HTTPException(403, "注册已关闭")
            if len(req.password) < 8:
                raise HTTPException(422, "密码至少 8 位")
            await consume(db, cfg, email, "register", req.code, request)
            gift = p.gift
        if await db.scalar(select(User.id).where((User.username == name) | (func.lower(User.email) == email))):
            raise HTTPException(409, "用户名或邮箱已存在")
        user = User(username=name, email=email, verified=cfg.commercial,
                    password_hash=await asyncio.to_thread(hash_password, req.password))
        db.add(user)
        await db.flush()
        await BillingService.get_or_create_account(db, user.id, gift)
        if cfg.commercial:
            db.add(CreditLedger(user_id=user.id, action="注册赠送", state="credited",
                                amount=gift, idempotency_key="gift:" + hashlib.sha256(email.encode()).hexdigest()))
            if email == cfg.admin_email.strip().lower() and not await db.get(Operation, "administrator"):
                user.role = "admin"
                db.add(Operation(id="administrator", value={"user_id": user.id}))
                audit(db, user.id, "administrator.bind", before="user", after="admin")
            await db.flush()
        return await session(db, user)

    @router.post("/auth/reset")
    async def reset(req: Reset, request: Request, db=Depends(get_db)):
        if not cfg.commercial:
            raise HTTPException(404)
        email = normalize(req.email)
        await consume(db, cfg, email, "reset", req.code, request)
        user = await db.scalar(select(User).where(func.lower(User.email) == email).with_for_update())
        if not user or not user.is_active:
            await db.commit()
            raise HTTPException(400, "无法重置此账号")
        user.password_hash = await asyncio.to_thread(hash_password, req.password)
        user.verified = True
        user.token_version += 1
        await db.commit()
        return {"ok": True}

    @router.post("/auth/login")
    async def login(req: Login, request: Request, db=Depends(get_db)):
        name = req.username.strip()
        if cfg.commercial:
            await throttle(db, cfg, "login/" + request.client.host, 300, 60)
            await throttle(db, cfg, "account/" + name.lower(), 300, 12)
            await db.commit()
        user = await db.scalar(select(User).where(
            func.lower(User.email) == name.lower() if "@" in name else User.username == name))
        if (not user or not user.is_active or (cfg.commercial and not user.verified)
                or not await asyncio.to_thread(verify_password, req.password, user.password_hash)):
            raise HTTPException(401, "用户名或密码错误，或账号不可用")
        return await session(db, user)

    return router
