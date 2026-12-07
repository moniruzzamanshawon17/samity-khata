from datetime import date

from sqlalchemy import Date, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChatUsage(Base):
    """Assistant questions asked per samity per month, for the plan quota."""

    __tablename__ = "chat_usage"

    samity_id: Mapped[int] = mapped_column(
        ForeignKey("samities.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[date] = mapped_column(Date, primary_key=True)  # first day of the month
    questions: Mapped[int] = mapped_column(Integer, server_default="0")
