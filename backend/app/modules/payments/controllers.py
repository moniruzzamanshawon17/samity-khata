from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse

from app.core.config import get_settings
from app.core.schemas import Page
from app.db.session import SessionDep
from app.integrations.payments import PaymentProvider, get_payment_provider
from app.modules.auth.dependencies import AdminUser, CurrentUser
from app.modules.auth.scope import narrow
from app.modules.payments.models import PaymentIntent, PaymentStatus
from app.modules.payments.schemas import (
    PaymentIntentAdminRead,
    PaymentIntentCreate,
    PaymentIntentRead,
    PaymentIntentStarted,
    ReconcileSummary,
    RefundRecord,
)
from app.modules.payments.services import PaymentService

router = APIRouter(prefix="/payments", tags=["payments"])
Provider = Annotated[PaymentProvider, Depends(get_payment_provider)]


@router.post(
    "/intents",
    response_model=PaymentIntentStarted,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Loan closed or amount above what is owed"}, 503: {"description": "Provider down"}},
)
async def start_payment(
    data: PaymentIntentCreate, user: CurrentUser, session: SessionDep, provider: Provider
) -> PaymentIntentStarted:
    """Start paying a loan instalment with bKash. Open `redirect_url` to approve it."""
    return await PaymentService(session, provider).start(user, data)


@router.get("/intents", response_model=Page[PaymentIntentAdminRead])
async def list_payments(
    actor: AdminUser,
    session: SessionDep,
    provider: Provider,
    status_: PaymentStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
) -> Page[PaymentIntentAdminRead]:
    """Online payments in your samity, newest first. `status=refund_due` lists
    money that was taken but could not be recorded and must be refunded."""
    return await PaymentService(session, provider).list_intents(actor, status_, page, size)


@router.post("/intents/{intent_id}/refund", response_model=PaymentIntentAdminRead,
             responses={422: {"description": "Not waiting for a refund"}})
async def mark_refunded(
    intent_id: int, data: RefundRecord, actor: AdminUser, session: SessionDep, provider: Provider
) -> PaymentIntent:
    """Record that a refund_due payment was refunded (in the bKash merchant portal)."""
    return await PaymentService(session, provider).mark_refunded(actor, intent_id, data)


@router.post("/reconcile", response_model=ReconcileSummary)
async def reconcile_payments(actor: AdminUser, session: SessionDep, provider: Provider) -> ReconcileSummary:
    """Check now with the provider on this samity's pending payments (the
    scheduled job does this for every samity)."""
    result = await PaymentService(session, provider).reconcile(samity_id=narrow(actor, None))
    return ReconcileSummary(**asdict(result))


@router.get("/intents/{intent_id}", response_model=PaymentIntentRead)
async def get_payment(intent_id: int, user: CurrentUser, session: SessionDep, provider: Provider) -> PaymentIntent:
    return await PaymentService(session, provider).get(user, intent_id)


@router.get("/callback", include_in_schema=False)
async def payment_callback(
    session: SessionDep,
    provider: Provider,
    intent: int = Query(..., gt=0),
    payment_id: str | None = Query(None, alias="paymentID", max_length=100),
    payment_id_v2: str | None = Query(None, alias="paymentId", max_length=100),
    status_: str = Query("failure", alias="status", max_length=20),
) -> RedirectResponse:
    """Where bKash sends the member's browser back. The payment is confirmed
    server to server before anything is recorded; then the member lands back
    in the app with the result."""
    result = await PaymentService(session, provider).complete(intent, payment_id or payment_id_v2, status_)
    outcome = "success" if result.status == PaymentStatus.COMPLETED else result.status
    target = f"{get_settings().FRONTEND_URL.rstrip('/')}/me/loan?payment={outcome}&intent={result.id}"
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)
