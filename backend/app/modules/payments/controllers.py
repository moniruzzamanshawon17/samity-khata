from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse

from app.core.config import get_settings
from app.db.session import SessionDep
from app.integrations.payments import PaymentProvider, get_payment_provider
from app.modules.auth.dependencies import CurrentUser
from app.modules.payments.models import PaymentIntent, PaymentStatus
from app.modules.payments.schemas import PaymentIntentCreate, PaymentIntentRead, PaymentIntentStarted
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
