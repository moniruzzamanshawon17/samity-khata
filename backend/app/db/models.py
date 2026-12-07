"""Imports every model so SQLAlchemy knows all tables and their foreign keys,
whichever entry point (API, script or test) opens a database session."""

from app.modules.audit.models import AuditLog  # noqa: F401
from app.modules.auth.models import PasswordResetToken, RefreshToken, User  # noqa: F401
from app.modules.bylaws.models import BylawChunk, BylawDocument  # noqa: F401
from app.modules.chat.models import ChatUsage  # noqa: F401
from app.modules.loans.models import Loan  # noqa: F401
from app.modules.members.models import Member  # noqa: F401
from app.modules.payments.models import PaymentIntent  # noqa: F401
from app.modules.reminders.models import Notification  # noqa: F401
from app.modules.samities.models import Samity  # noqa: F401
from app.modules.transactions.models import Transaction  # noqa: F401
