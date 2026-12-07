from fastapi import APIRouter, File, Form, Response, UploadFile

from app.db.session import SessionDep
from app.modules.auth.dependencies import AdminUser
from app.modules.imports.schemas import ImportResult
from app.modules.imports.services import ImportService, template
from app.modules.reports.excel import XLSX_MEDIA_TYPE

router = APIRouter(prefix="/imports", tags=["imports"])


@router.get("/members/template.xlsx", response_class=Response, responses={200: {"content": {XLSX_MEDIA_TYPE: {}}}})
async def member_template(_: AdminUser) -> Response:
    return Response(
        content=template(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="samity-khata-members-template.xlsx"'},
    )


@router.post(
    "/members",
    response_model=ImportResult,
    responses={422: {"description": "Bad file, or rows with problems (nothing saved)"}},
)
async def import_members(
    user: AdminUser,
    session: SessionDep,
    file: UploadFile = File(..., description="An .xlsx with columns member_no, name, phone, joined_on, opening_savings_taka"),
    dry_run: bool = Form(True, description="Check only; set false to save"),
    samity_id: int | None = Form(None, gt=0, description="Superadmin only"),
) -> ImportResult:
    """Import an existing register. Check it with dry_run first; saving is all-or-nothing."""
    return await ImportService(session).members(user, await file.read(), samity_id=samity_id, dry_run=dry_run)
