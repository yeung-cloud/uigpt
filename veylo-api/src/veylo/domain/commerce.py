"""Public service configuration. Secrets are never part of a run snapshot."""
import base64
import os
from decimal import Decimal

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from veylo.core.config import Settings
from veylo.domain.models import Credential, Operation, Audit, User
from veylo.providers.llm import MODEL_CATALOG

PROVIDERS = {"openai", "dashscope", "apiyi", "bocha", "tavily"}
TOOLS = {"image", "search", "automation", "video", "sculta"}
UNIT = Decimal("0.000001")


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    registration_open: bool = True
    gift: float = Field(100, ge=0, le=1_000_000)
    max_upload_mb: int = Field(16, ge=1, le=64)
    max_storage_mb: int = Field(256, ge=1, le=102400)
    max_parallel: int = Field(2, ge=1, le=8)
    max_output_tokens: int = Field(2048, ge=1, le=32768)
    models: list[str] = []
    default_model: str = ""
    tools: list[str] = []
    prices: dict[str, float] = {}
    mail_from: str = Field("", max_length=128)
    mail_user: str = Field("", max_length=128)
    mail_host: str = Field("", max_length=128)
    mail_port: int = Field(465, ge=1, le=65535)

    @model_validator(mode="after")
    def valid(self):
        names = TOOLS | {f"{m}:{k}" for m in MODEL_CATALOG for k in ("input", "output")}
        if (set(self.models) - MODEL_CATALOG.keys() or set(self.tools) - TOOLS
                or self.default_model not in (self.models or [""])
                or self.prices.keys() - names or self.mail_port not in (465, 587)
                or any(c in self.mail_from + self.mail_user for c in "\r\n")
                or any(v < 0 or v > 1_000_000 or Decimal(str(v)) % UNIT
                       for v in [self.gift, *self.prices.values()])):
            raise ValueError("无效的服务配置、邮件端口或价格")
        return self


async def policy(db, cfg):
    row = await db.get(Operation, "policy", populate_existing=True)
    if row:
        value = dict(row.value)
        if value["mail_host"] != cfg.mail_host:
            value.update(mail_host=cfg.mail_host, mail_port=cfg.mail_port,
                         mail_from=cfg.mail_from, mail_user=cfg.mail_user)
        return Policy(**value), row.version
    return Policy(mail_host=cfg.mail_host, mail_from=cfg.mail_from,
                  mail_user=cfg.mail_user, mail_port=cfg.mail_port), 0


async def snapshot(db, cfg):
    p, version = await policy(db, cfg)
    return dict(p.model_dump(exclude={"mail_host", "mail_user", "mail_from", "mail_port"}),
                version=version)


def audit(db, actor, action, **detail):
    db.add(Audit(actor_id=actor, action=action, detail=detail))


def cipher(cfg):
    raw = base64.b64decode(cfg.master_key, validate=True)
    if len(raw) != 32 or cfg.master_key == cfg.jwt_secret:
        raise RuntimeError("需要独立的 32 字节加密密钥")
    return AESGCM(raw)


async def set_key(db, cfg, owner, provider, key):
    if provider not in PROVIDERS and not (owner == "platform" and provider == "smtp"):
        raise HTTPException(404, "不支持的服务")
    if provider == "smtp":
        await db.merge(Operation(id="smtp_host", value={"host": cfg.mail_host}))
    row = await db.get(Credential, (owner, provider), with_for_update=True)
    before = bool(row)
    if key is None:
        if row:
            await db.delete(row)
    else:
        nonce = os.urandom(12)
        if not row:
            row = Credential(owner=owner, provider=provider)
            db.add(row)
        sealed = cipher(cfg).encrypt(nonce, key.encode(), f"{owner}/{provider}/1".encode())
        row.ciphertext = base64.b64encode(nonce + sealed).decode()
        row.version = 1
    return before


async def mail_override(db, cfg):
    binding = await db.get(Operation, "smtp_host", populate_existing=True)
    return binding and binding.value["host"] == cfg.mail_host


async def providers(db, owner, cfg=None):
    names = list(await db.scalars(select(Credential.provider).where(Credential.owner == owner)))
    if "smtp" in names and (not cfg or not await mail_override(db, cfg)):
        names.remove("smtp")
    return names


async def secret(db, cfg, owner, provider):
    if provider == "smtp" and not await mail_override(db, cfg):
        return ""
    row = await db.get(Credential, (owner, provider), populate_existing=True)
    if not row:
        return ""
    try:
        data = base64.b64decode(row.ciphertext, validate=True)
        aad = f"{owner}/{provider}/{row.version}".encode()
        return cipher(cfg).decrypt(data[:12], data[12:], aad).decode()
    except Exception:
        raise RuntimeError("密钥无法解密，请重新配置") from None


async def active(db, uid):
    user = await db.get(User, uid, populate_existing=True)
    if not user or not user.is_active or not user.verified:
        raise RuntimeError("账号已停用或未验证")
    return user


def permitted(model, plan, source):
    return model in plan["models"] and (source == "personal" or all(
        f"{model}:{k}" in plan["prices"] for k in ("input", "output")))


async def credentials(db, cfg, run, candidates):
    await active(db, run.user_id)
    owner = run.user_id if run.source == "personal" else "platform"
    keys = {f"{name}_api_key": "" for name in PROVIDERS}
    for name in candidates:
        value = await secret(db, cfg, owner, name)
        if value:
            keys[name + "_api_key"] = value
            break
    else:
        raise RuntimeError("所选来源未配置所需密钥或密钥已移除")
    # Construct only outbound service settings. Never inherit ambient keys or URLs.
    return Settings.model_construct(**keys, search_provider=name,
                                    output_limit=run.tariff["max_output_tokens"], public_mode=True)
