"""SMS reminders for loan instalments, in Bangla.

- instalment_due: the next unpaid instalment falls due within DUE_SOON_DAYS.
- instalment_overdue: an instalment is past the 15-day grace (Clause 5.1).

Run daily (scripts/send_reminders.py as a cron job). Each reminder has a ref
like "loan:12:2026-07-10", unique per kind, so a second run on the same day,
or a crash and retry, never texts anyone twice.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.notify import NotifyError, SmsMessage, SmsSender
from app.modules.loans import bylaw_rules as rules
from app.modules.loans.repositories import LoanRepository
from app.modules.loans.services import row_states
from app.modules.members.models import Member, MemberStatus
from app.modules.reminders.models import Notification
from app.modules.samities.models import Samity

DUE_SOON_DAYS = 3
BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn_taka(paisa: int) -> str:
    return f"৳{paisa // 100:,}".translate(BN_DIGITS)


def bn_date(day: date) -> str:
    return day.strftime("%d/%m/%Y").translate(BN_DIGITS)


@dataclass(frozen=True)
class Reminder:
    member_id: int
    phone: str
    kind: str
    ref: str
    body: str


class ReminderService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.loans = LoanRepository(session)

    async def pending(self, samity_id: int | None, today: date | None = None) -> list[Reminder]:
        """Reminders that are due now and haven't been sent yet."""
        today = today or date.today()
        member_q = select(Member).where(Member.status == MemberStatus.ACTIVE)
        if samity_id is not None:
            member_q = member_q.where(Member.samity_id == samity_id)
        members = {m.id: m for m in (await self.session.execute(member_q)).scalars().all()}
        samities = {s.id: s.name for s in (await self.session.execute(select(Samity))).scalars().all()}
        loans = await self.loans.open_loans(list(members))
        payments = await self.loans.payments([loan.id for loan in loans])

        candidates: list[Reminder] = []
        for loan in loans:
            member = members[loan.member_id]
            plan = rules.repayment_schedule(loan.principal_paisa, loan.term_months, loan.annual_rate_bp)
            due_dates = rules.instalment_due_dates(loan.start_on, len(plan))
            repaid = sum(p.amount_paisa for p in payments.get(loan.id, []))
            states = row_states([r.payment_paisa for r in plan], due_dates, repaid, closed=False, today=today)
            samity = samities.get(member.samity_id, "")
            for row, due_on, state in zip(plan, due_dates, states):
                ref = f"loan:{loan.id}:{due_on.isoformat()}"
                if state == "overdue":
                    candidates.append(Reminder(member.id, member.phone, "instalment_overdue", ref,
                        f"{samity}: {member.name}, {bn_date(due_on)} তারিখের কিস্তি {bn_taka(row.payment_paisa)} "
                        "বকেয়া আছে। দ্রুত পরিশোধ করুন, নাহলে জরিমানা প্রযোজ্য হবে।"))
                    break  # one overdue reminder per loan is enough
                if state in ("upcoming", "due") and 0 <= (due_on - today).days <= DUE_SOON_DAYS:
                    candidates.append(Reminder(member.id, member.phone, "instalment_due", ref,
                        f"{samity}: {member.name}, আপনার কিস্তি {bn_taka(row.payment_paisa)} "
                        f"{bn_date(due_on)} তারিখে দিতে হবে। ধন্যবাদ।"))
                    break
        if not candidates:
            return []
        sent = {
            (kind, ref)
            for kind, ref in (await self.session.execute(
                select(Notification.kind, Notification.ref).where(
                    Notification.ref.in_([c.ref for c in candidates])
                )
            )).all()
        }
        return [c for c in candidates if (c.kind, c.ref) not in sent]

    async def send(self, sender: SmsSender, samity_id: int | None, today: date | None = None) -> tuple[int, int]:
        """Send pending reminders. Returns (sent, failed). A failure is retried next run."""
        sent = failed = 0
        for reminder in await self.pending(samity_id, today):
            # Claim the reminder first: if two runs overlap, only one inserts the row.
            claimed = await self.session.execute(
                insert(Notification)
                .values(member_id=reminder.member_id, kind=reminder.kind, ref=reminder.ref,
                        channel="sms", body=reminder.body)
                .on_conflict_do_nothing(constraint="uq_notifications_kind_ref")
                .returning(Notification.id)
            )
            if claimed.scalar_one_or_none() is None:
                continue
            try:
                await sender.send(SmsMessage(to=reminder.phone, body=reminder.body))
            except NotifyError:
                await self.session.rollback()  # un-claim, so the next run tries again
                failed += 1
                continue
            await self.session.commit()
            sent += 1
        return sent, failed
