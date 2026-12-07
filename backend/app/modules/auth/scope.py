"""Tenant scope: which samity's data a signed-in user may touch.

Every samity is a separate customer of the platform, so an admin or collector
of one samity must never see another samity's members, money or bylaws.

- superadmin (the platform operator): every samity, scope is None.
- admin / staff: only the samity in users.samity_id.
- customer: the samity of their linked member (they are further limited to
  their own member records elsewhere). An unlinked customer sees no samity.

Records outside the scope are reported as 404, not 403, so a caller can't
probe which ids exist in other samities.
"""

from app.core.exceptions import NotFoundError
from app.modules.auth.models import User, UserRole

NO_SAMITY = 0  # ids start at 1, so a filter on 0 matches nothing


def samity_scope(user: User) -> int | None:
    """The one samity this user is limited to, or None for every samity."""
    if user.role == UserRole.SUPERADMIN:
        return None
    return user.samity_id if user.samity_id is not None else NO_SAMITY


def in_scope(user: User, samity_id: int) -> bool:
    scope = samity_scope(user)
    return scope is None or scope == samity_id


def ensure_in_scope(user: User, samity_id: int, what: str = "Record") -> None:
    if not in_scope(user, samity_id):
        raise NotFoundError(f"{what} not found")


def narrow(user: User, requested: int | None) -> int | None:
    """Combine an optional ?samity_id= filter with the caller's scope.

    A superadmin's request is used as given; anyone else gets their own samity,
    and asking for a different one is a 404."""
    scope = samity_scope(user)
    if scope is None:
        return requested
    if requested is not None and requested != scope:
        raise NotFoundError("Samity not found")
    return scope
