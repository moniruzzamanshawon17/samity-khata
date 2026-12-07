from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ForbiddenError
from app.core.schemas import Page
from app.modules.audit.services import audit, changed, snapshot
from app.modules.auth.models import User, UserRole
from app.modules.auth.scope import in_scope, samity_scope
from app.modules.samities.models import Samity
from app.modules.samities.repositories import SamityRepository
from app.modules.samities.schemas import SamityCreate, SamityRead, SamityUpdate

SAMITY_NOT_FOUND = "Samity not found"
NAME_TAKEN = "A samity with this name already exists"


class SamityService:
    def __init__(self, repo: SamityRepository) -> None:
        self.repo = repo

    async def get(self, samity_id: int, user: User) -> Samity:
        samity = await self.repo.get(samity_id)
        if samity is None or not in_scope(user, samity.id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, SAMITY_NOT_FOUND)
        return samity

    async def list(self, user: User, page: int, size: int) -> Page[SamityRead]:
        items, total = await self.repo.list(
            only_id=samity_scope(user), offset=(page - 1) * size, limit=size
        )
        return Page(
            items=[SamityRead.model_validate(s) for s in items],
            total=total,
            page=page,
            size=size,
        )

    async def create(self, data: SamityCreate, user: User | None = None) -> Samity:
        if await self.repo.get_by_name(data.name) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN)
        samity = await self._save(Samity(**data.model_dump()))
        audit(self.repo.session, actor_id=user.id if user else None, samity_id=samity.id, entity="samity",
              entity_id=samity.id, action="create", after=snapshot(samity))
        return samity

    async def update(self, samity_id: int, data: SamityUpdate, user: User) -> Samity:
        samity = await self.get(samity_id, user)
        before = snapshot(samity)
        changes = data.model_dump(exclude_unset=True)
        if "plan" in changes and user.role != UserRole.SUPERADMIN:
            raise ForbiddenError("Only the platform can change a samity's plan")

        new_name = changes.get("name")
        if new_name and new_name != samity.name:
            if await self.repo.get_by_name(new_name) is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN)

        for field, value in changes.items():
            setattr(samity, field, value)
        old, new = changed(before, snapshot(samity))
        if new:
            audit(self.repo.session, actor_id=user.id, samity_id=samity.id, entity="samity",
                  entity_id=samity.id, action="update", before=old, after=new)
        return await self._save(samity)

    async def _save(self, samity: Samity) -> Samity:
        try:
            return await self.repo.save(samity)
        except IntegrityError:
            raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN) from None