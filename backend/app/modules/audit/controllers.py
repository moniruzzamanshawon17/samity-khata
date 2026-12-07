from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.core.schemas import Page
from app.db.session import SessionDep
from app.modules.audit.models import AuditLog
from app.modules.audit.schemas import AuditLogRead
from app.modules.auth.dependencies import AdminUser
from app.modules.auth.models import User
from app.modules.auth.scope import narrow

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=Page[AuditLogRead])
async def list_audit_logs(
    actor: AdminUser,
    session: SessionDep,
    entity: str | None = Query(None, max_length=40, description="member, loan, samity, user, bylaw, transaction"),
    entity_id: int | None = Query(None, gt=0),
    actor_id: int | None = Query(None, gt=0),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
) -> Page[AuditLogRead]:
    """Changes in your samity, newest first."""
    conditions = []
    if (samity_id := narrow(actor, None)) is not None:
        conditions.append(AuditLog.samity_id == samity_id)
    if entity:
        conditions.append(AuditLog.entity == entity)
    if entity_id:
        conditions.append(AuditLog.entity_id == entity_id)
    if actor_id:
        conditions.append(AuditLog.actor_id == actor_id)

    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    rows = await session.execute(
        select(AuditLog, User.name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    items = [
        AuditLogRead.model_validate(log).model_copy(update={"actor_name": name}) for log, name in rows.all()
    ]
    return Page(items=items, total=total or 0, page=page, size=size)
