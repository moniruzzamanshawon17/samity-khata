from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimeSpent


class SamityPlan(StrEnum):
    """Subscription tiers (README: Business model). Sets the assistant quota."""

    KHATA = "khata"
    SAMITY = "samity"
    BRANCH = "branch"


# Assistant questions per samity per calendar month.
CHAT_QUOTA = {SamityPlan.KHATA: 100, SamityPlan.SAMITY: 1000, SamityPlan.BRANCH: 3000}


class Samity(TimeSpent, Base):
    __tablename__ = "samities"
    __table_args__ = (
        CheckConstraint(
            "monthly_deposit_paisa > 0", name="ck_samities_monthly_deposit_positive"
        ),
        CheckConstraint("plan IN ('khata', 'samity', 'branch')", name="ck_samities_plan"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    union: Mapped[str] = mapped_column(String(100))
    monthly_deposit_paisa: Mapped[int] = mapped_column(BigInteger)
    plan: Mapped[str] = mapped_column(String(20), server_default=SamityPlan.SAMITY.value)
    bylaw_document_id: Mapped[int | None] = mapped_column(
        # use_alter: samities and bylaw_documents reference each other.
        ForeignKey(
            "bylaw_documents.id",
            ondelete="SET NULL",
            use_alter=True,
            name="samities_bylaw_document_id_fkey",
        )
    )
