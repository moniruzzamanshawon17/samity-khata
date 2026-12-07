from fastapi import APIRouter

from app.db.session import SessionDep
from app.modules.auth.dependencies import CurrentUser, StaffUser
from app.modules.dashboard.schemas import DashboardSummary, MyAccount
from app.modules.dashboard.services import DashboardService

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary", response_model=DashboardSummary)
async def dashboard_summary(user: StaffUser, session: SessionDep) -> DashboardSummary:
    """Totals for the secretary's dashboard, for the caller's samity."""
    return await DashboardService(session).summary(user)


@router.get("/me/account", response_model=MyAccount)
async def my_account(user: CurrentUser, session: SessionDep) -> MyAccount:
    """The caller's own member records, balances and loans, in one call."""
    return await DashboardService(session).my_account(user)
