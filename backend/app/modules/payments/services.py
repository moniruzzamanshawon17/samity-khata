import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError, ServiceUnavailableError, UnprocessableError
from app.core.schemas import Page
from app.integrations.payments import PaymentError, PaymentProvider, PaymentState
from app.modules.audit.services import audit
from app.modules.auth.models import User
from app.modules.auth.scope import ensure_in_scope, narrow
from app.modules.loans.models import OPEN_STATUSES
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import LoanService, position_of
from app.modules.members.models import Member
from app.modules.members.repositories import MemberRepository
from app.modules.payments.models import PaymentIntent, PaymentStatus
from app.modules.payments.schemas import (
    PaymentIntentAdminRead,
    PaymentIntentCreate,
    PaymentIntentStarted,
    RefundRecord,
)
from app.modules.samities.repositories import SamityRepository
from app.modules.transactions.models import TransactionType
from app.modules.transactions.repositories import TransactionRepository
from app.modules.transactions.schemas import NewTransactionType, TransactionCreate
from app.modules.transactions.services import TransactionService

logger = logging.getLogger(__name__)


@dataclass
class ReconcileResult:
    checked: int = 0
    completed: int = 0
    expired: int = 0
    refund_due: int = 0
    still_pending: int = 0
    errors: int = 0


class PaymentService:
    def __init__(self, session: AsyncSession, provider: PaymentProvider) -> None:
        self.session = session
        self.provider = provider
        members, samities = MemberRepository(session), SamityRepository(session)
        transactions, loans = TransactionRepository(session), LoanRepository(session)
        self.loan_repo = loans
        self.loans = LoanService(loans, members, samities, transactions)
        self.transactions = TransactionService(transactions, members, loans, samities)

    async def start(self, user: User, data: PaymentIntentCreate) -> PaymentIntentStarted:
        """A member (or a collector for them) starts paying an instalment online."""
        loan = await self.loans._get_visible(data.loan_id, user)  # scope + "own loan" checks
        if loan.status not in OPEN_STATUSES:
            raise UnprocessableError("This loan is already closed")
        position = position_of(loan, (await self.loan_repo.payments([loan.id])).get(loan.id, []))
        amount = data.amount_paisa or min(position.due_now_paisa or loan.instalment_paisa, position.outstanding_paisa)
        if amount > position.outstanding_paisa:
            raise UnprocessableError(f"At most {position.outstanding_paisa} paisa is owed on this loan")

        intent = PaymentIntent(
            member_id=loan.member_id, loan_id=loan.id, amount_paisa=amount,
            provider=self.provider.name, created_by=user.id,
        )
        self.session.add(intent)
        await self.session.flush()
        callback = f"{get_settings().API_PUBLIC_URL.rstrip('/')}/api/v1/payments/callback?intent={intent.id}"
        try:
            created = await self.provider.create(
                amount_paisa=amount, invoice=f"SK-{intent.id}", payer_ref=str(loan.member_id), callback_url=callback
            )
        except PaymentError as exc:
            logger.warning("Payment create failed: %s", exc)
            raise ServiceUnavailableError("The payment service is not available; try again later") from None
        intent.provider_payment_id = created.provider_payment_id
        await self.session.commit()
        return PaymentIntentStarted(intent_id=intent.id, amount_paisa=amount, redirect_url=created.redirect_url)

    async def complete(self, intent_id: int, payment_id: str | None, status: str) -> PaymentIntent:
        """Handle the provider's redirect. Safe to call more than once."""
        intent = (
            await self.session.execute(
                select(PaymentIntent).where(PaymentIntent.id == intent_id).with_for_update()
            )
        ).scalar_one_or_none()
        if intent is None:
            raise NotFoundError("Payment not found")
        if intent.status != PaymentStatus.PENDING:
            return intent  # already handled (a refresh, bKash calling twice, or the reconcile job)
        if status != "success" or not payment_id or payment_id != intent.provider_payment_id:
            intent.status = PaymentStatus.CANCELLED if status == "cancel" else PaymentStatus.FAILED
            await self.session.commit()
            return intent

        try:
            verified = await self.provider.execute(payment_id)
        except PaymentError as exc:
            # Left pending: scripts/reconcile_payments.py asks the provider later.
            logger.warning("Payment execute failed for intent %s: %s", intent.id, exc)
            raise ServiceUnavailableError("Could not confirm the payment; it will show once confirmed") from None
        return await self._settle(intent, verified.completed, verified.amount_paisa, verified.trx_id)

    async def _settle(self, intent: PaymentIntent, completed: bool, paid_paisa: int, trx_id: str | None
                      ) -> PaymentIntent:
        """The provider has answered: record the repayment, or say why not."""
        if not completed:
            intent.status = PaymentStatus.FAILED  # nothing was taken
            await self.session.commit()
            return intent
        if paid_paisa != intent.amount_paisa:
            # Money moved, but not the amount we asked for. Don't guess: refund it.
            logger.error("Payment %s amount mismatch: paid %s, expected %s", intent.id, paid_paisa,
                         intent.amount_paisa)
            return await self._refund_due(intent.id, trx_id,
                                          f"Provider took {paid_paisa} paisa, expected {intent.amount_paisa}")

        intent_id_, created_by = intent.id, intent.created_by
        payer = await self.session.get(User, created_by)
        if payer is None:
            raise NotFoundError("User not found")
        try:
            # The idempotency key makes a second callback return the same repayment.
            tx = await self.transactions.record(
                TransactionCreate(
                    member_id=intent.member_id, type=NewTransactionType.REPAYMENT,
                    amount_paisa=intent.amount_paisa, loan_id=intent.loan_id,
                ),
                payer,
                idempotency_key=f"payment-{intent_id_}",
            )
        except AppError as exc:
            # Money was taken but the bylaw refused it (e.g. the loan was closed
            # in the office meanwhile). The secretary refunds it from the Payments page.
            logger.error("Paid intent %s could not be recorded: %s", intent_id_, exc.detail)
            return await self._refund_due(intent_id_, trx_id, f"Paid but not recorded: {exc.detail}")

        intent = await self._reload(intent_id_)
        intent.status = PaymentStatus.COMPLETED
        intent.provider_trx_id = trx_id
        intent.transaction_id = tx.id
        intent.completed_at = datetime.now(UTC)
        member = await MemberRepository(self.session).get(intent.member_id)
        audit(self.session, actor_id=created_by, samity_id=member.samity_id if member else None, entity="payment",
              entity_id=intent.id, action="complete",
              after={"amount_paisa": intent.amount_paisa, "trx_id": trx_id, "transaction_id": tx.id,
                     "type": TransactionType.REPAYMENT.value})
        await self.session.commit()
        return intent

    async def _refund_due(self, intent_id: int, trx_id: str | None, why: str) -> PaymentIntent:
        await self.session.rollback()  # drop anything half-done by the failed recording
        intent = await self._reload(intent_id)
        intent.status = PaymentStatus.REFUND_DUE
        intent.provider_trx_id = trx_id
        intent.note = why
        member = await MemberRepository(self.session).get(intent.member_id)
        audit(self.session, actor_id=None, samity_id=member.samity_id if member else None, entity="payment",
              entity_id=intent.id, action="refund_due", after={"trx_id": trx_id, "note": why})
        await self.session.commit()
        return intent

    async def reconcile(self, *, samity_id: int | None = None, now: datetime | None = None,
                        settle_after: timedelta = timedelta(minutes=2)) -> ReconcileResult:
        """Ask the provider about payments still pending: the member approved but
        their browser never came back, or our execute call timed out. Run every
        few minutes (scripts/reconcile_payments.py). Safe to run while callbacks
        arrive: each intent is locked, and recording is idempotent."""
        now = now or datetime.now(UTC)
        expire_before = now - timedelta(minutes=get_settings().PAYMENT_EXPIRE_MINUTES)
        query = select(PaymentIntent.id).where(
            PaymentIntent.status == PaymentStatus.PENDING,
            PaymentIntent.provider == self.provider.name,
            PaymentIntent.created_at < now - settle_after,  # give the normal callback a chance first
        )
        if samity_id is not None:
            query = query.join(Member, Member.id == PaymentIntent.member_id).where(Member.samity_id == samity_id)
        ids = list((await self.session.scalars(query.order_by(PaymentIntent.id))).all())
        await self.session.rollback()

        result = ReconcileResult()
        for intent_id in ids:
            intent = (
                await self.session.execute(
                    select(PaymentIntent).where(PaymentIntent.id == intent_id,
                                                PaymentIntent.status == PaymentStatus.PENDING)
                    .with_for_update(skip_locked=True)  # a callback is handling it right now
                )
            ).scalar_one_or_none()
            if intent is None:
                await self.session.rollback()
                continue
            result.checked += 1
            try:
                state = (await self.provider.query(intent.provider_payment_id)
                         if intent.provider_payment_id else PaymentState("pending"))
                if state.state == "approved":
                    verified = await self.provider.execute(intent.provider_payment_id or "")
                    state = PaymentState("completed" if verified.completed else "pending",
                                         verified.amount_paisa, verified.trx_id)
            except PaymentError as exc:
                logger.warning("Reconcile: provider error for intent %s: %s", intent_id, exc)
                result.errors += 1
                await self.session.rollback()
                continue

            if state.state == "completed":
                settled = await self._settle(intent, True, state.amount_paisa, state.trx_id)
                if settled.status == PaymentStatus.COMPLETED:
                    result.completed += 1
                else:
                    result.refund_due += 1
            elif intent.created_at < expire_before:
                intent.status = PaymentStatus.EXPIRED
                await self.session.commit()
                result.expired += 1
            else:
                await self.session.rollback()
                result.still_pending += 1
        return result

    async def list_intents(self, actor: User, status: str | None, page: int, size: int) -> Page[PaymentIntentAdminRead]:
        """Online payments in the actor's samity, newest first."""
        conditions = []
        if (samity_id := narrow(actor, None)) is not None:
            conditions.append(Member.samity_id == samity_id)
        if status:
            conditions.append(PaymentIntent.status == status)
        base = select(PaymentIntent, Member).join(Member, Member.id == PaymentIntent.member_id).where(*conditions)
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self.session.execute(
            base.order_by(PaymentIntent.id.desc()).offset((page - 1) * size).limit(size)
        )
        items = [
            PaymentIntentAdminRead.model_validate(intent).model_copy(
                update={"member_name": member.name, "member_no": member.member_no}
            )
            for intent, member in rows.all()
        ]
        return Page(items=items, total=total or 0, page=page, size=size)

    async def mark_refunded(self, actor: User, intent_id: int, data: RefundRecord) -> PaymentIntent:
        """The secretary refunded a refund_due payment (in the bKash merchant portal)."""
        intent = (
            await self.session.execute(select(PaymentIntent).where(PaymentIntent.id == intent_id).with_for_update())
        ).scalar_one_or_none()
        member = await MemberRepository(self.session).get(intent.member_id) if intent else None
        if intent is None or member is None:
            raise NotFoundError("Payment not found")
        ensure_in_scope(actor, member.samity_id, "Payment")
        if intent.status != PaymentStatus.REFUND_DUE:
            raise UnprocessableError("Only a payment waiting for a refund can be marked refunded")
        before = {"status": intent.status, "note": intent.note}
        intent.status = PaymentStatus.REFUNDED
        intent.refunded_by = actor.id
        intent.refunded_at = datetime.now(UTC)
        intent.note = f"{intent.note or ''}\nRefunded: {data.note}".strip()
        audit(self.session, actor_id=actor.id, samity_id=member.samity_id, entity="payment", entity_id=intent.id,
              action="refund", before=before, after={"status": intent.status, "note": data.note})
        await self.session.commit()
        return await self._reload(intent_id)

    async def _reload(self, intent_id: int) -> PaymentIntent:
        """Fetch the intent again: recording the repayment committed (or rolled
        back) the session, so the object we held may be stale."""
        intent = await self.session.get(PaymentIntent, intent_id, populate_existing=True)
        if intent is None:
            raise NotFoundError("Payment not found")
        return intent

    async def get(self, user: User, intent_id: int) -> PaymentIntent:
        intent = await self.session.get(PaymentIntent, intent_id)
        if intent is None:
            raise NotFoundError("Payment not found")
        await self.loans._get_visible(intent.loan_id, user)  # same visibility as the loan
        return intent
