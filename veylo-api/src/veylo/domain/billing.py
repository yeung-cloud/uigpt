from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.domain.models import CreditAccount, CreditLedger


class InsufficientCreditsError(Exception):
    pass


class BillingService:
    """Atomic, idempotent hold -> settle | release credit ledger."""

    @staticmethod
    async def get_or_create_account(
        db: AsyncSession, user_id: str, initial_credits: int = 1000
    ) -> CreditAccount:
        res = await db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
        acct = res.scalar_one_or_none()
        if acct is None:
            acct = CreditAccount(user_id=user_id, balance=initial_credits, held=0)
            try:
                async with db.begin_nested():
                    db.add(acct)
                    await db.flush()
            except IntegrityError:
                res = await db.execute(select(CreditAccount).where(CreditAccount.user_id == user_id))
                acct = res.scalar_one()
        return acct

    @staticmethod
    async def hold(
        db: AsyncSession,
        *,
        user_id: str,
        idempotency_key: str,
        action: str,
        amount: int,
    ) -> CreditLedger:
        if amount < 0:
            raise ValueError("扣费金额不能为负数")

        existing_res = await db.execute(
            select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key)
        )
        existing = existing_res.scalar_one_or_none()
        if existing is not None:
            if existing.user_id != user_id:
                raise PermissionError("幂等键归属不匹配，禁止跨用户复用积分流水")
            return existing

        await BillingService.get_or_create_account(db, user_id)

        # Atomic conditional deduction prevents concurrent overdraft / lost updates
        upd = await db.execute(
            update(CreditAccount)
            .where(CreditAccount.user_id == user_id, CreditAccount.balance >= amount)
            .values(
                balance=CreditAccount.balance - amount,
                held=CreditAccount.held + amount,
            )
        )
        if upd.rowcount != 1:
            acct = await BillingService.get_or_create_account(db, user_id)
            raise InsufficientCreditsError(f"积分余额不足：需要 {amount}，当前可用 {acct.balance}")

        ledger = CreditLedger(
            user_id=user_id,
            idempotency_key=idempotency_key,
            action=action,
            amount=amount,
            state="held",
        )
        try:
            async with db.begin_nested():
                db.add(ledger)
                await db.flush()
        except IntegrityError:
            # Concurrent duplicate hold: undo our balance deduction and return existing ledger
            await db.execute(
                update(CreditAccount)
                .where(CreditAccount.user_id == user_id)
                .values(
                    balance=CreditAccount.balance + amount,
                    held=CreditAccount.held - amount,
                )
            )
            res = await db.execute(
                select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key)
            )
            existing = res.scalar_one()
            if existing.user_id != user_id:
                raise PermissionError("幂等键归属不匹配，禁止跨用户复用积分流水")
            return existing

        await db.flush()
        return ledger

    @staticmethod
    async def settle(db: AsyncSession, *, idempotency_key: str) -> CreditLedger:
        res = await db.execute(select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key))
        ledger = res.scalar_one_or_none()
        if ledger is None:
            raise LookupError(f"未找到积分预占记录: {idempotency_key}")
        if ledger.state == "settled":
            return ledger
        if ledger.state == "released":
            raise ValueError("已释放的预占记录不能再次结算")

        # Atomic state transition: only the winner decrements held
        upd = await db.execute(
            update(CreditLedger)
            .where(CreditLedger.idempotency_key == idempotency_key, CreditLedger.state == "held")
            .values(state="settled")
        )
        if upd.rowcount == 1:
            await db.execute(
                update(CreditAccount)
                .where(CreditAccount.user_id == ledger.user_id)
                .values(held=CreditAccount.held - ledger.amount)
            )
        await db.flush()
        await db.refresh(ledger)
        return ledger

    @staticmethod
    async def release(db: AsyncSession, *, idempotency_key: str) -> CreditLedger:
        res = await db.execute(select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key))
        ledger = res.scalar_one_or_none()
        if ledger is None:
            raise LookupError(f"未找到积分预占记录: {idempotency_key}")
        if ledger.state == "released":
            return ledger
        if ledger.state == "settled":
            raise ValueError("已结算的记录不可直接释放")

        # Atomic state transition: prevents concurrent double-refund
        upd = await db.execute(
            update(CreditLedger)
            .where(CreditLedger.idempotency_key == idempotency_key, CreditLedger.state == "held")
            .values(state="released")
        )
        if upd.rowcount == 1:
            await db.execute(
                update(CreditAccount)
                .where(CreditAccount.user_id == ledger.user_id)
                .values(
                    held=CreditAccount.held - ledger.amount,
                    balance=CreditAccount.balance + ledger.amount,
                )
            )
        await db.flush()
        await db.refresh(ledger)
        return ledger
