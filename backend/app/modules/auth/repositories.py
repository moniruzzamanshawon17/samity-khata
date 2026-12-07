from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import PasswordResetToken, RefreshToken, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def list(
        self, *, samity_id: int | None, q: str | None, offset: int, limit: int
    ) -> tuple[Sequence[User], int]:
        conditions = []
        if samity_id is not None:
            conditions.append(User.samity_id == samity_id)
        if q:
            conditions.append(or_(User.name.icontains(q, autoescape=True), User.email.icontains(q, autoescape=True)))
        total = await self.session.scalar(select(func.count()).select_from(User).where(*conditions))
        result = await self.session.execute(
            select(User).where(*conditions).order_by(User.id).offset(offset).limit(limit)
        )
        return result.scalars().all(), total or 0

    async def create(self, user: User) -> User:
        """Raises IntegrityError if the email is already taken."""
        self.session.add(user)
        try:
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
        await self.session.refresh(user)
        return user

    async def commit(self) -> None:
        await self.session.commit()


class TokenRepository:
    """Refresh tokens and password reset tokens, looked up by their SHA-256."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def add(self, token: RefreshToken | PasswordResetToken) -> None:
        self.session.add(token)

    async def refresh_for_update(self, token_hash: str) -> RefreshToken | None:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
        return result.scalar_one_or_none()

    async def revoke_family(self, family_id: str) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    async def revoke_all_for_user(self, user_id: int) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    async def reset_for_update(self, token_hash: str) -> PasswordResetToken | None:
        result = await self.session.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash).with_for_update()
        )
        return result.scalar_one_or_none()

    async def commit(self) -> None:
        await self.session.commit()
