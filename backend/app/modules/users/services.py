from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, UnprocessableError
from app.core.schemas import Page
from app.core.security import hash_password
from app.modules.audit.services import audit, changed, snapshot
from app.modules.auth.models import User, UserRole
from app.modules.auth.repositories import TokenRepository, UserRepository
from app.modules.auth.schemas import UserRead
from app.modules.auth.scope import in_scope, narrow
from app.modules.users.schemas import UserCreate, UserUpdate

EMAIL_TAKEN = "Email is already registered"


class UserService:
    """An admin manages the logins of their own samity: adds collectors,
    promotes or disables them. Customers sign up themselves."""

    def __init__(self, repo: UserRepository, tokens: TokenRepository) -> None:
        self.repo = repo
        self.tokens = tokens

    async def list(self, actor: User, *, q: str | None, page: int, size: int) -> Page[UserRead]:
        items, total = await self.repo.list(
            samity_id=narrow(actor, None), q=q, offset=(page - 1) * size, limit=size
        )
        return Page(items=[UserRead.model_validate(u) for u in items], total=total, page=page, size=size)

    async def create(self, actor: User, data: UserCreate) -> User:
        samity_id = narrow(actor, data.samity_id)
        if samity_id is None:
            raise UnprocessableError("samity_id is required for admin and staff accounts")
        email = data.email.lower()
        if await self.repo.get_by_email(email) is not None:
            raise ConflictError(EMAIL_TAKEN)
        user = User(
            name=data.name,
            email=email,
            password_hash=hash_password(data.password),
            role=data.role,
            samity_id=samity_id,
        )
        try:
            user = await self.repo.create(user)
        except IntegrityError:
            raise ConflictError(EMAIL_TAKEN) from None
        audit(self.repo.session, actor_id=actor.id, samity_id=user.samity_id, entity="user",
              entity_id=user.id, action="create", after=snapshot(user))
        return user

    async def update(self, actor: User, user_id: int, data: UserUpdate) -> User:
        user = await self.repo.get_by_id(user_id)
        if user is None or user.samity_id is None or not in_scope(actor, user.samity_id):
            raise NotFoundError("User not found")
        changes = data.model_dump(exclude_unset=True)
        if user.id == actor.id and ({"role", "is_active"} & changes.keys()):
            raise UnprocessableError("You can't change your own role or disable yourself")
        if "role" in changes and user.role not in (UserRole.ADMIN, UserRole.STAFF):
            raise ForbiddenError("Only admin and staff roles can be changed here")

        before = snapshot(user)
        for field, value in changes.items():
            setattr(user, field, value)
        old, new = changed(before, snapshot(user))
        if new:
            audit(self.repo.session, actor_id=actor.id, samity_id=user.samity_id, entity="user",
                  entity_id=user.id, action="update", before=old, after=new)
        if changes.get("is_active") is False:
            # Disabling ends every session now, not when the access token runs out.
            await self.tokens.revoke_all_for_user(user.id)
        await self.repo.commit()
        return user
