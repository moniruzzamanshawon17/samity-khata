"""Writing audit rows. Call `audit(...)` in the same session as the change,
before that session commits, so the change and its audit row are saved together."""

from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import request_id_var
from app.modules.audit.models import AuditLog

# Never copied into the audit trail.
SECRET_FIELDS = frozenset({"password_hash", "token_hash"})


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


def snapshot(obj: Any) -> dict[str, Any]:
    """The row's column values as JSON-safe data, without secrets."""
    mapper = sa_inspect(obj).mapper
    return {
        col.key: _json_safe(getattr(obj, col.key))
        for col in mapper.column_attrs
        if col.key not in SECRET_FIELDS
    }


def changed(before: dict[str, Any], after: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Only the fields that differ, so an audit row shows the edit at a glance."""
    keys = [k for k in after if before.get(k) != after.get(k) and k not in ("updated_at",)]
    return {k: before.get(k) for k in keys}, {k: after[k] for k in keys}


def audit(
    session: AsyncSession,
    *,
    actor_id: int | None,
    samity_id: int | None,
    entity: str,
    entity_id: int | None,
    action: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_id=actor_id,
            samity_id=samity_id,
            entity=entity,
            entity_id=entity_id,
            action=action,
            before=before,
            after=after,
            request_id=request_id_var.get(),
        )
    )
