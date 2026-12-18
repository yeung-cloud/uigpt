"""Reserve before I/O, then reconcile actual usage under the original tariff."""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from uuid import uuid4

from fastapi import HTTPException
from openai import APIStatusError
from sqlalchemy import select, update, func

from veylo.core import sandbox
from veylo.domain.billing import BillingService, InsufficientCreditsError
from veylo.domain.commerce import UNIT, active, audit, credentials, permitted, providers, snapshot
from veylo.domain.models import CreditAccount, CreditLedger, Usage, User, AgentRun
from veylo.domain.recovery import close_stale
from veylo.providers.llm import MODEL_CATALOG, OpenAICompatibleGateway, ModelUnavailableError


def price(plan, name, source):
    free = source == "personal" and name in ("search", "image")
    if name not in plan["tools"] or (not free and name not in plan["prices"]):
        raise ModelUnavailableError("该工具未开放或未定价")
    return Decimal(0) if free else Decimal(str(plan["prices"][name]))


def token_fee(rates, inputs, outputs):
    return (Decimal(str(rates["input"])) * inputs + Decimal(str(rates["output"])) * outputs) / 1000


async def reserve(db, uid, run_id, model, source, rates, limit, *, identifier=None):
    await db.scalar(select(User.id).where(User.id == uid).with_for_update())
    await active(db, uid)
    if await db.scalar(select(Usage.id).where(Usage.user_id == uid, Usage.state == "review")):
        raise ModelUnavailableError("存在待核对调用，已暂停服务，请联系管理员")
    live = await db.scalar(select(func.count()).select_from(Usage).where(
        Usage.user_id == uid, Usage.state == "held", Usage.model != "automation"))
    if live >= limit:
        raise ModelUnavailableError("已达到并发限制")
    if model == "automation":
        running = await db.scalar(select(func.count()).select_from(Usage).where(
            Usage.user_id == uid, Usage.state == "held", Usage.model == "automation"))
        if running >= limit:
            raise ModelUnavailableError("已达到定时任务并发限制")
    key = identifier or "call_" + uuid4().hex
    if await db.get(Usage, key):
        raise ModelUnavailableError("请勿重放已执行的调用")
    amount = Decimal(str(rates["maximum"])).quantize(UNIT, rounding=ROUND_CEILING)
    if not await db.get(CreditAccount, uid):
        raise ModelUnavailableError("积分账户未初始化")
    try:
        await BillingService.hold(db, user_id=uid, idempotency_key=key, action=model, amount=amount)
    except InsufficientCreditsError:
        raise ModelUnavailableError("可用积分不足，未发起调用") from None
    usage = Usage(id=key, user_id=uid, run_id=run_id, model=model, source=source,
                  prices=rates, reserved=amount)
    db.add(usage)
    await db.commit()
    return usage


async def finish(db, entry, *, inputs=0, outputs=0, fixed=None, release=False, unknown=False):
    old = entry.state
    if old not in ("held", "review"):
        return False
    state = "review" if unknown else "released" if release else "settled"
    claim = await db.execute(update(Usage).where(Usage.id == entry.id, Usage.state == old)
                             .values(state=state))
    if claim.rowcount != 1:
        return False
    ledger = await db.scalar(select(CreditLedger).where(
        CreditLedger.idempotency_key == entry.id).with_for_update())
    if not ledger or ledger.state != old or ledger.user_id != entry.user_id:
        raise RuntimeError("流水状态冲突")
    ledger.state = state
    if unknown:
        return True
    cost = Decimal(0)
    if not release and fixed is None:
        # Bill the difference between rounded cumulative totals, not rounded per-call fees.
        siblings = await db.scalars(select(Usage).where(Usage.run_id == entry.run_id,
            Usage.model == entry.model, Usage.state == "settled", Usage.id != entry.id))
        previous = sum((token_fee(u.prices, u.input_tokens, u.output_tokens) for u in siblings), Decimal(0))
        raw = token_fee(entry.prices, inputs, outputs)
        cost = ((previous + raw).quantize(UNIT, rounding=ROUND_HALF_UP)
                - previous.quantize(UNIT, rounding=ROUND_HALF_UP))
    elif not release:
        cost = Decimal(str(fixed)).quantize(UNIT, rounding=ROUND_HALF_UP)
    cost = min(cost, entry.reserved)
    entry.input_tokens, entry.output_tokens = inputs, outputs
    entry.amount = cost
    if not release:
        ledger.amount = cost
    result = await db.execute(update(CreditAccount).where(
        CreditAccount.user_id == entry.user_id, CreditAccount.held >= entry.reserved
    ).values(held=CreditAccount.held-entry.reserved,
             balance=CreditAccount.balance+(entry.reserved-cost)))
    if result.rowcount != 1:
        raise RuntimeError("预占余额不一致")
    await db.flush()
    return True


async def reconcile(db, key, inputs, outputs, actor, reason):
    entry = await db.get(Usage, key, with_for_update=True)
    if not entry or entry.state != "review":
        raise HTTPException(409, "该记录不可重复核对")
    if "input" not in entry.prices and (inputs or outputs):
        raise HTTPException(422, "非模型调用无成品仅可释放")
    if not await finish(db, entry, inputs=inputs, outputs=outputs, release=not (inputs or outputs)):
        raise HTTPException(409, "核对冲突")
    audit(db, actor, "usage.review", target=key, before=str(entry.reserved), after=str(entry.amount),
          input_tokens=inputs, output_tokens=outputs, reason=reason)


async def sweep(db):
    now = datetime.now(timezone.utc)
    await close_stale(db, now)
    rows = await db.scalars(select(Usage).where(Usage.state.in_(("held", "review")),
        Usage.created_at < now-timedelta(hours=1)).with_for_update(skip_locked=True))
    for row in rows:
        if row.created_at.replace(tzinfo=timezone.utc) < now-timedelta(hours=24):
            await finish(db, row, release=True)
            audit(db, "system", "usage.expired", target=row.id, before=str(row.reserved), after="0")
        elif row.state == "held":
            await finish(db, row, unknown=True)
    await db.commit()


async def prepare(db, cfg, run, entry, candidates, guard, *, service=None):
    # A concurrent revoke can commit while we wait for a reservation.
    try:
        current = await snapshot(db, cfg)
        if service:
            price(current, service, run.source)
        elif not permitted(entry.model, current, run.source):
            raise ModelUnavailableError("模型已暂停")
        scoped = await credentials(db, cfg, run, candidates)
        scoped.output_limit = min(scoped.output_limit, current["max_output_tokens"])
        if await db.scalar(select(AgentRun.status).where(AgentRun.id == run.id,
                AgentRun.user_id == run.user_id)) != "running" or not await guard():
            raise ModelUnavailableError("已取消或撤回授权")
        return scoped
    except (Exception, asyncio.CancelledError) as exc:
        await finish(db, entry, release=True)
        await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise ModelUnavailableError("授权、密钥或服务已失效，已释放预占") from None


async def sample(db, cfg, run, guard, **kwargs):
    plan = run.tariff
    current = await snapshot(db, cfg)
    owner = run.user_id if run.source == "personal" else "platform"
    keys = await providers(db, owner)
    preference = kwargs.pop("model_preference")
    candidates = [preference] if preference != "auto" else [plan["default_model"], *plan["models"]]
    for name in candidates:
        cap = MODEL_CATALOG.get(name)
        if (cap and cap.provider in keys and permitted(name, plan, run.source)
                and permitted(name, current, run.source)
                and (not kwargs.get("requires_vision") or cap.supports_vision)):
            break
    else:
        raise ModelUnavailableError("所选来源无可用模型，请检查密钥、模型权限和定价")
    output_limit = min(plan["max_output_tokens"], current["max_output_tokens"])
    rates = {k: plan["prices"][name + ":" + k] if run.source == "platform" else 0
             for k in ("input", "output")}
    budget = len(json.dumps(kwargs, ensure_ascii=False).encode()) + 1024
    rates.update(version=plan["version"], maximum=str(token_fee(rates, budget, output_limit)))
    entry = await reserve(db, run.user_id, run.id, name, run.source, rates, current["max_parallel"])
    scoped = await prepare(db, cfg, run, entry, [cap.provider], guard)
    scoped.output_limit = min(output_limit, scoped.output_limit)
    try:
        async with asyncio.timeout(150):
            resp = await OpenAICompatibleGateway(scoped).sample(model_preference=name, **kwargs)
    except (Exception, asyncio.CancelledError) as exc:
        rejected = isinstance(exc, APIStatusError) and exc.status_code in (400, 401, 403, 404, 422, 429)
        await finish(db, entry, release=rejected, unknown=not rejected)
        await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise ModelUnavailableError("供应商拒绝请求，已释放预占" if rejected else "调用结果未知，等待核对") from None
    if not resp.usage_known or any(type(v) is not int or v < 0 for v in
                                   (resp.prompt_tokens, resp.completion_tokens)):
        await finish(db, entry, unknown=True)
        await db.commit()
        raise ModelUnavailableError("缺少实际用量，等待核对")
    await finish(db, entry, inputs=resp.prompt_tokens, outputs=resp.completion_tokens)
    await db.commit()
    return resp


@asynccontextmanager
async def media(db, cfg, uid, service, units):
    """Charge only after successful archive, in the same transaction as its version."""
    if not cfg or not cfg.commercial:
        yield None
        return
    plan = await snapshot(db, cfg)
    rate = price(plan, service, "platform")
    if not sandbox.available(service):
        raise HTTPException(503, "隔离引擎未就绪，暂不开放")
    entry = await reserve(db, uid, uuid4().hex, service, "platform",
                          dict(maximum=str(rate * units), unit=str(rate), version=plan["version"]),
                          plan["max_parallel"])
    key = entry.id
    measurement = {"units": units}
    try:
        yield measurement
        await finish(db, entry, fixed=rate * Decimal(str(measurement["units"])))
        await db.commit()
    except BaseException as exc:
        await db.rollback()
        held = await db.get(Usage, key)
        if held:
            await finish(db, held, release=True)
            await db.commit()
        if isinstance(exc, Exception) and not isinstance(exc, HTTPException):
            raise HTTPException(422, "处理失败，未归档或扣费") from None
        raise
