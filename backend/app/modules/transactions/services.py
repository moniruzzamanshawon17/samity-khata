from __future__ import annotations

import builtins
from collections.abc import Sequence
from datetime import date

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
)
from app.modules.audit.services import audit, snapshot
from app.modules.auth.models import User, UserRole
from app.modules.auth.scope import in_scope, samity_scope
from app.modules.loans import bylaw_rules as rules
from app.modules.loans.calculations import Payment
from app.modules.loans.models import Loan, LoanStatus
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import position_of, sync_status
from app.modules.members.models import Member
from app.modules.members.repositories import MemberRepository
from app.modules.samities.repositories import SamityRepository
from app.modules.transactions.models import Transaction, TransactionType
from app.modules.transactions.repositories import TransactionRepository
from app.modules.transactions.schemas import (
    BalanceRead,
    TransactionCreate,
    TransactionPage,
    TransactionRead,
    TransactionTotals,
)

ALREADY_REVERSED = "This transaction has already been reversed"


class TransactionService:
    def __init__(
        self,
        repo: TransactionRepository,
        members: MemberRepository,
        loans: LoanRepository,
        samities: SamityRepository,
    ) -> None:
        self.repo = repo
        self.members = members
        self.loans = loans
        self.samities = samities

    async def record(
        self, data: TransactionCreate, recorded_by: User, idempotency_key: str | None = None
    ) -> Transaction:
        """Record money. With an idempotency key, a retry of the same request
        (double tap, lost response, offline queue) returns the first transaction
        instead of recording the money twice."""
        member = await self.repo.lock_member(data.member_id)
        if member is None or not in_scope(recorded_by, member.samity_id):
            raise NotFoundError("Member not found")
        if idempotency_key is not None:
            # The member row is locked, so a concurrent retry waits here and
            # then finds the first one's row.
            earlier = await self.repo.get_by_idempotency_key(recorded_by.id, idempotency_key)
            if earlier is not None:
                return self._same_request(earlier, data)

        if data.type == TransactionType.WITHDRAWAL:
            if recorded_by.role != UserRole.ADMIN:
                raise ForbiddenError("Collectors cannot record withdrawals (Clause 6.2)")
            await self._check_withdrawal(member, data.amount_paisa, data.occurred_on)
        if data.type == TransactionType.REPAYMENT:
            if data.loan_id is None:  # the schema requires it; this narrows the type
                raise UnprocessableError("A repayment needs a loan_id")
            await self._apply_repayment(
                data.loan_id, member, data.amount_paisa, data.occurred_on
            )

        # Saving commits the transaction and any loan status change together.
        try:
            return await self.repo.save(
                Transaction(
                    member_id=member.id,
                    type=data.type,
                    amount_paisa=data.amount_paisa,
                    occurred_on=data.occurred_on,
                    recorded_by=recorded_by.id,
                    loan_id=data.loan_id,
                    idempotency_key=idempotency_key,
                )
            )
        except IntegrityError:
            if idempotency_key is None:
                raise
            earlier = await self.repo.get_by_idempotency_key(recorded_by.id, idempotency_key)
            if earlier is None:
                raise
            return self._same_request(earlier, data)

    @staticmethod
    def _same_request(earlier: Transaction, data: TransactionCreate) -> Transaction:
        same = (
            earlier.member_id == data.member_id
            and earlier.type == data.type
            and earlier.amount_paisa == data.amount_paisa
            and earlier.loan_id == data.loan_id
        )
        if not same:
            raise ConflictError("This Idempotency-Key was already used for a different transaction")
        return earlier

    async def reverse(self, transaction_id: int, recorded_by: User) -> Transaction:
        original = await self.repo.get(transaction_id)
        if original is None:
            raise NotFoundError("Transaction not found")
        owner = await self.members.get(original.member_id)
        if owner is None or not in_scope(recorded_by, owner.samity_id):
            raise NotFoundError("Transaction not found")
        if original.type == TransactionType.REVERSAL:
            raise UnprocessableError("A reversal cannot itself be reversed")

        member = await self.repo.lock_member(original.member_id)
        if member is None:
            raise NotFoundError("Member not found")
        if await self.repo.get_reversal_of(original.id) is not None:
            raise ConflictError(ALREADY_REVERSED)
        if original.type == TransactionType.DEPOSIT:
            # Taking a deposit back out must not leave the savings negative.
            await self._ensure_savings_cover(member, original.amount_paisa)
        if original.type == TransactionType.REPAYMENT and original.loan_id is not None:
            # Undoing a repayment raises what's owed, and may reopen a closed loan.
            loan = await self.loans.get_for_update(original.loan_id)
            if loan is None:
                raise NotFoundError("Loan not found")
            payments = await self._payments(loan)
            payments.remove(Payment(original.occurred_on, original.amount_paisa))
            sync_status(loan, payments)

        audit(self.repo.session, actor_id=recorded_by.id, samity_id=owner.samity_id, entity="transaction",
              entity_id=original.id, action="reverse", before=snapshot(original))
        try:
            return await self.repo.save(
                Transaction(
                    member_id=original.member_id,
                    type=TransactionType.REVERSAL,
                    amount_paisa=original.amount_paisa,
                    occurred_on=date.today(),
                    recorded_by=recorded_by.id,
                    loan_id=original.loan_id,
                    reverses_id=original.id,
                )
            )
        except IntegrityError:
            # reverses_id is unique: another request reversed it at the same moment.
            raise ConflictError(ALREADY_REVERSED) from None

    async def list(
        self,
        user: User,
        *,
        member_id: int | None,
        date_from: date | None,
        date_to: date | None,
        page: int,
        size: int,
        recorded_by: int | None = None,
    ) -> TransactionPage:
        if date_from and date_to and date_from > date_to:
            raise UnprocessableError("'from' must be on or before 'to'")

        member_ids = await self._visible_member_ids(user, member_id)
        rows, total, sums = await self.repo.list(
            member_ids=member_ids,
            samity_id=samity_scope(user),
            recorded_by=recorded_by,
            date_from=date_from,
            date_to=date_to,
            offset=(page - 1) * size,
            limit=size,
        )
        items = [
            TransactionRead.model_validate(tx).model_copy(
                update={"reversed_by_id": reversed_by}
            )
            for tx, reversed_by in rows
        ]
        return TransactionPage(
            items=items,
            total=total,
            page=page,
            size=size,
            totals=TransactionTotals(
                deposits_paisa=sums.deposits,
                withdrawals_paisa=sums.withdrawals,
                repayments_paisa=sums.repayments,
                in_paisa=sums.deposits + sums.repayments,
                out_paisa=sums.withdrawals,
            ),
        )

    async def balance(self, member: Member) -> BalanceRead:
        totals = await self.repo.totals(member.id)
        samity = await self.samities.get(member.samity_id)
        if samity is None:  # members.samity_id is a NOT NULL foreign key
            raise NotFoundError("Samity not found")
        unpaid = rules.unpaid_deposits(
            member.joined_on, date.today(), totals.deposits, samity.monthly_deposit_paisa
        )
        return BalanceRead(
            member_id=member.id,
            total_deposits_paisa=totals.deposits,
            total_withdrawals_paisa=totals.withdrawals,
            total_repayments_paisa=totals.repayments,
            savings_balance_paisa=totals.savings,
            monthly_deposit_paisa=samity.monthly_deposit_paisa,
            unpaid_deposits=unpaid,
            bylaw_status=rules.member_status(unpaid),
            max_withdrawal_paisa=rules.max_withdrawal(
                totals.savings, await self._open_loan_principal(member)
            ),
            loan_ceiling_paisa=rules.loan_ceiling(totals.savings, None),
        )

    async def _visible_member_ids(
        self, user: User, member_id: int | None
    ) -> Sequence[int] | None:
        """Which members' transactions the caller may list. None means all."""
        if user.role != UserRole.CUSTOMER:
            # The samity scope is applied in the query; an outside member is a 404.
            if member_id is not None:
                member = await self.members.get(member_id)
                if member is None or not in_scope(user, member.samity_id):
                    raise NotFoundError("Member not found")
                return [member_id]
            return None

        own_ids = await self.repo.member_ids_for_user(user.id)
        if member_id is None:
            return own_ids
        if member_id not in own_ids:
            if await self.members.get(member_id) is None:
                raise NotFoundError("Member not found")
            raise ForbiddenError("You can only view your own transactions")
        return [member_id]

    async def _apply_repayment(
        self, loan_id: int, member: Member, amount_paisa: int, paid_on: date
    ) -> None:
        loan = await self.loans.get_for_update(loan_id)
        if loan is None:
            raise NotFoundError("Loan not found")
        if loan.member_id != member.id:
            raise UnprocessableError("This loan belongs to another member")
        if loan.status == LoanStatus.CLOSED:
            raise UnprocessableError("This loan is already fully repaid")
        if paid_on < loan.start_on:
            raise UnprocessableError("A repayment cannot be dated before the loan started")

        payments = await self._payments(loan)
        with_new = payments + [Payment(paid_on, amount_paisa)]
        if position_of(loan, with_new).excess_paisa > 0:
            owed = position_of(loan, payments).outstanding_paisa
            raise UnprocessableError(
                f"Repayment is more than the {owed} paisa needed to close the loan"
            )
        sync_status(loan, with_new)

    async def _check_withdrawal(self, member: Member, amount_paisa: int, on: date) -> None:
        """Clause 3.5: at most 50% of savings, keep a third of any loan principal,
        and only once in any 12 months. The 15-day notice is not tracked."""
        totals = await self.repo.totals(member.id)
        limit = rules.max_withdrawal(totals.savings, await self._open_loan_principal(member))
        if amount_paisa > limit:
            raise UnprocessableError(
                f"At most {limit} paisa can be withdrawn now (Clause 3.5)"
            )
        last = await self.repo.last_withdrawal_on(member.id)
        if last is not None and abs((on - last).days) < rules.WITHDRAWAL_INTERVAL_DAYS:
            raise UnprocessableError(
                f"Only one withdrawal is allowed in any 12 months; the last was on {last} (Clause 3.5)"
            )

    async def _open_loan_principal(self, member: Member) -> int:
        loan = await self.loans.get_open_for_member(member.id)
        if loan is None:
            return 0
        return position_of(loan, await self._payments(loan)).principal_outstanding_paisa

    async def _payments(self, loan: Loan) -> builtins.list[Payment]:
        return builtins.list((await self.loans.payments([loan.id])).get(loan.id, []))

    async def _ensure_savings_cover(self, member: Member, amount_paisa: int) -> None:
        totals = await self.repo.totals(member.id)
        if amount_paisa > totals.savings:
            raise UnprocessableError(
                f"Insufficient balance: savings are {totals.savings} paisa",
            )
