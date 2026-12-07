from collections.abc import Sequence
from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.modules.members.models import Member
from app.modules.transactions.models import Transaction, TransactionType


class Totals(NamedTuple):
    deposits: int
    withdrawals: int
    repayments: int

    @property
    def savings(self) -> int:
        return self.deposits - self.withdrawals


def _in_samity(samity_id: int) -> ColumnElement[bool]:
    return Transaction.member_id.in_(select(Member.id).where(Member.samity_id == samity_id))


def _net_sums() -> tuple[Any, list[Any]]:
    """Sum expressions for deposits, withdrawals and repayments, where a reversal
    counts (negatively) against the type of the transaction it reverses.
    Returns the aliased "original" table to outer-join on reverses_id."""
    original = aliased(Transaction)
    effective_type = func.coalesce(original.type, Transaction.type)
    signed_amount = case(
        (Transaction.type == TransactionType.REVERSAL, -Transaction.amount_paisa),
        else_=Transaction.amount_paisa,
    )

    def total_for(tx_type: TransactionType) -> Any:
        return func.coalesce(func.sum(case((effective_type == tx_type, signed_amount), else_=0)), 0)

    return original, [
        total_for(TransactionType.DEPOSIT),
        total_for(TransactionType.WITHDRAWAL),
        total_for(TransactionType.REPAYMENT),
    ]


class TransactionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, transaction_id: int) -> Transaction | None:
        return await self.session.get(Transaction, transaction_id)

    async def get_reversal_of(self, transaction_id: int) -> Transaction | None:
        result = await self.session.execute(
            select(Transaction).where(Transaction.reverses_id == transaction_id)
        )
        return result.scalar_one_or_none()

    async def lock_member(self, member_id: int) -> Member | None:
        """Lock the member row until commit, so two withdrawals for the same
        member can't both pass the balance check at the same time."""
        result = await self.session.execute(
            select(Member).where(Member.id == member_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def totals(self, member_id: int) -> Totals:
        """Sum every transaction by type. A reversal counts against the type of
        the transaction it reverses."""
        return (await self.totals_for([member_id])).get(member_id, Totals(0, 0, 0))

    async def totals_for(self, member_ids: Sequence[int]) -> dict[int, Totals]:
        """Totals for many members in one query (lists and the dashboard).
        Members with no transactions are left out; treat them as zero."""
        if not member_ids:
            return {}
        original, sums = _net_sums()
        rows = await self.session.execute(
            select(Transaction.member_id, *sums)
            .select_from(Transaction)
            .outerjoin(original, Transaction.reverses_id == original.id)
            .where(Transaction.member_id.in_(member_ids))
            .group_by(Transaction.member_id)
        )
        return {member_id: Totals(int(d), int(w), int(r)) for member_id, d, w, r in rows.all()}

    async def net_totals(self, conditions: Sequence[ColumnElement[bool]]) -> Totals:
        """Net deposits, withdrawals and repayments over the rows matching `conditions`."""
        original, sums = _net_sums()
        row = (
            await self.session.execute(
                select(*sums)
                .select_from(Transaction)
                .outerjoin(original, Transaction.reverses_id == original.id)
                .where(*conditions)
            )
        ).one()
        return Totals(int(row[0]), int(row[1]), int(row[2]))

    async def monthly_net(
        self, samity_id: int | None, since: date
    ) -> dict[str, Totals]:
        """Net totals per calendar month ("2026-07") since a date, for charts."""
        original, sums = _net_sums()
        month = func.to_char(Transaction.occurred_on, "YYYY-MM")
        conditions: list[ColumnElement[bool]] = [Transaction.occurred_on >= since]
        if samity_id is not None:
            conditions.append(_in_samity(samity_id))
        rows = await self.session.execute(
            select(month, *sums)
            .select_from(Transaction)
            .outerjoin(original, Transaction.reverses_id == original.id)
            .where(*conditions)
            .group_by(month)
        )
        return {m: Totals(int(d), int(w), int(r)) for m, d, w, r in rows.all()}

    async def payers_since(self, samity_id: int | None, since: date, tx_type: TransactionType) -> int:
        """How many distinct members (deposits) or loans (repayments) paid since a date,
        not counting entries that were reversed."""
        reversal = aliased(Transaction)
        column = Transaction.loan_id if tx_type == TransactionType.REPAYMENT else Transaction.member_id
        conditions: list[ColumnElement[bool]] = [
            Transaction.type == tx_type,
            Transaction.occurred_on >= since,
            reversal.id.is_(None),
        ]
        if samity_id is not None:
            conditions.append(_in_samity(samity_id))
        return int(
            await self.session.scalar(
                select(func.count(func.distinct(column)))
                .select_from(Transaction)
                .outerjoin(reversal, reversal.reverses_id == Transaction.id)
                .where(*conditions)
            )
            or 0
        )

    async def list(
        self,
        *,
        member_ids: Sequence[int] | None,
        samity_id: int | None = None,
        recorded_by: int | None = None,
        date_from: date | None,
        date_to: date | None,
        offset: int,
        limit: int,
    ) -> tuple[list[tuple[Transaction, int | None]], int, Totals]:
        """Returns (transaction, id of its reversal or None) pairs, the total count,
        and net totals over every matching row (not just this page).
        `member_ids=None` means every member."""
        conditions: list[ColumnElement[bool]] = []
        if samity_id is not None:
            conditions.append(_in_samity(samity_id))
        if recorded_by is not None:
            conditions.append(Transaction.recorded_by == recorded_by)
        if member_ids is not None:
            conditions.append(Transaction.member_id.in_(member_ids))
        if date_from is not None:
            conditions.append(Transaction.occurred_on >= date_from)
        if date_to is not None:
            conditions.append(Transaction.occurred_on <= date_to)

        total = await self.session.scalar(
            select(func.count()).select_from(Transaction).where(*conditions)
        )

        reversal = aliased(Transaction)
        result = await self.session.execute(
            select(Transaction, reversal.id)
            .outerjoin(reversal, reversal.reverses_id == Transaction.id)
            .where(*conditions)
            .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())
            .offset(offset)
            .limit(limit)
        )
        sums = await self.net_totals(conditions)
        return [(tx, reversed_by) for tx, reversed_by in result.all()], total or 0, sums

    async def last_withdrawal_on(self, member_id: int) -> date | None:
        """Date of the member's latest withdrawal that wasn't reversed."""
        reversal = aliased(Transaction)
        return await self.session.scalar(
            select(func.max(Transaction.occurred_on))
            .outerjoin(reversal, reversal.reverses_id == Transaction.id)
            .where(
                Transaction.member_id == member_id,
                Transaction.type == TransactionType.WITHDRAWAL,
                reversal.id.is_(None),
            )
        )

    async def member_ids_for_user(self, user_id: int) -> Sequence[int]:
        result = await self.session.execute(
            select(Member.id).where(Member.user_id == user_id)
        )
        return result.scalars().all()

    async def get_by_idempotency_key(self, recorded_by: int, key: str) -> Transaction | None:
        result = await self.session.execute(
            select(Transaction).where(
                Transaction.recorded_by == recorded_by, Transaction.idempotency_key == key
            )
        )
        return result.scalar_one_or_none()

    async def save(self, transaction: Transaction) -> Transaction:
        """Raises IntegrityError if a constraint is violated."""
        self.session.add(transaction)
        try:
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
        await self.session.refresh(transaction)
        return transaction
