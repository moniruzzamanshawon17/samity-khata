from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.db.session import SessionDep
from app.integrations.notify import SmsSender, get_sms_sender
from app.modules.auth.dependencies import AdminUser
from app.modules.auth.scope import narrow
from app.modules.reminders.services import ReminderService

router = APIRouter(prefix="/reminders", tags=["reminders"])


class PendingReminder(BaseModel):
    member_id: int
    phone: str
    kind: str
    body: str


class SendResult(BaseModel):
    sent: int
    failed: int


@router.get("", response_model=list[PendingReminder])
async def pending_reminders(user: AdminUser, session: SessionDep) -> list[PendingReminder]:
    """The SMS reminders that would go out now for your samity (nothing is sent)."""
    reminders = await ReminderService(session).pending(narrow(user, None))
    return [PendingReminder(member_id=r.member_id, phone=r.phone, kind=r.kind, body=r.body) for r in reminders]


@router.post("/send", response_model=SendResult)
async def send_reminders(
    user: AdminUser, session: SessionDep, sender: Annotated[SmsSender, Depends(get_sms_sender)]
) -> SendResult:
    """Send them now. The daily job does the same; nothing is ever sent twice."""
    sent, failed = await ReminderService(session).send(sender, narrow(user, None))
    return SendResult(sent=sent, failed=failed)
