from fastapi import APIRouter, Query, Response

from app.db.session import SessionDep
from app.modules.auth.dependencies import AdminUser
from app.modules.members.dependencies import AccessibleMember
from app.modules.reports.excel import XLSX_MEDIA_TYPE
from app.modules.reports.services import ReportService, parse_month

router = APIRouter(tags=["reports"])


def _xlsx(filename: str, data: bytes) -> Response:
    return Response(
        content=data,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/khata.xlsx", response_class=Response, responses={200: {"content": {XLSX_MEDIA_TYPE: {}}}})
async def khata_report(
    user: AdminUser,
    session: SessionDep,
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$", description="YYYY-MM; defaults to this month"),
    samity_id: int | None = Query(None, gt=0, description="Superadmin only; admins get their own samity"),
) -> Response:
    """The month's khata as Excel: each member's position plus every entry."""
    filename, data = await ReportService(session).khata(user, parse_month(month), samity_id)
    return _xlsx(filename, data)


@router.get(
    "/members/{member_id}/statement.xlsx",
    response_class=Response,
    responses={200: {"content": {XLSX_MEDIA_TYPE: {}}}, 403: {"description": "Another member's statement"}},
)
async def member_statement(member: AccessibleMember, session: SessionDep) -> Response:
    """A member's full statement as Excel. Members can download their own."""
    filename, data = await ReportService(session).statement(member)
    return _xlsx(filename, data)
