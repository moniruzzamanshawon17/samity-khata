import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError, ServiceUnavailableError, UnprocessableError
from app.integrations.payments import PaymentError, PaymentProvider
from app.modules.audit.services import audit
from app.modules.auth.models import User
from app.modules.loans.models import OPEN_STATUSES
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import LoanService, position_of
from app.modules.members.repositories import MemberRepository
from app.modules.payments.models import PaymentIntent, PaymentStatus
from app.modules.payments.schemas import PaymentIntentCreate, PaymentIntentStarted
from app.modules.samities.repositories import SamityRepository
from app.modules.transactions.models import TransactionType
from app.modules.transactions.repositories import TransactionRepository
from app.modules.transactions.schemas import NewTransactionType, TransactionCreate
from app.modules.transactions.services import TransactionService

logger = logging.getLogger(__name__)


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
            return intent  # already handled (a refresh, or bKash calling twice)
        if status != "success" or not payment_id or payment_id != intent.provider_payment_id:
            intent.status = PaymentStatus.CANCELLED if status == "cancel" else PaymentStatus.FAILED
            await self.session.commit()
            return intent

        try:
            verified = await self.provider.execute(payment_id)
        except PaymentError as exc:
            logger.warning("Payment execute failed for intent %s: %s", intent.id, exc)
            raise ServiceUnavailableError("Could not confirm the payment; it will show once confirmed") from None
        if not verified.completed or verified.amount_paisa != intent.amount_paisa:
            logger.warning("Payment %s not completed or amount mismatch: %s", intent.id, verified)
            intent.status = PaymentStatus.FAILED
            await self.session.commit()
            return intent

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
            # in the office meanwhile). Keep it visible for the secretary to refund.
            logger.error("Paid intent %s could not be recorded: %s", intent_id_, exc.detail)
            intent = await self._reload(intent_id_)
            intent.status = PaymentStatus.FAILED
            intent.provider_trx_id = verified.trx_id
            await self.session.commit()
            return intent

        intent = await self._reload(intent_id_)
        intent.status = PaymentStatus.COMPLETED
        intent.provider_trx_id = verified.trx_id
        intent.transaction_id = tx.id
        intent.completed_at = datetime.now(UTC)
        member = await MemberRepository(self.session).get(intent.member_id)
        audit(self.session, actor_id=created_by, samity_id=member.samity_id if member else None, entity="payment",
              entity_id=intent.id, action="complete",
              after={"amount_paisa": intent.amount_paisa, "trx_id": verified.trx_id, "transaction_id": tx.id,
                     "type": TransactionType.REPAYMENT.value})
        await self.session.commit()
        return intent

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
