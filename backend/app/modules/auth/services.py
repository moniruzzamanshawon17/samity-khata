import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError, UnprocessableError
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    new_opaque_token,
    token_digest,
    verify_password,
)
from app.integrations.notify import EmailMessage, EmailSender
from app.modules.auth.models import PasswordResetToken, RefreshToken, User, UserRole
from app.modules.auth.repositories import TokenRepository, UserRepository
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse

EMAIL_TAKEN = "Email is already registered"
BAD_CREDENTIALS = "Incorrect email or password"
SESSION_EXPIRED = "Your session has expired; please log in again"
BAD_RESET_LINK = "This reset link is invalid or has expired"


@dataclass(frozen=True)
class LoginResult:
    tokens: TokenResponse
    refresh_token: str  # goes into the httpOnly cookie, never the JSON body


class AuthService:
    def __init__(self, repo: UserRepository, tokens: TokenRepository) -> None:
        self.repo = repo
        self.tokens = tokens

    async def register(self, data: RegisterRequest) -> User:
        email = data.email.lower()
        if await self.repo.get_by_email(email) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN)

        # Public sign-up always creates a customer. Admin and staff accounts
        # are created by an admin (POST /users) or scripts/create_user.py.
        user = User(
            name=data.name,
            email=email,
            password_hash=hash_password(data.password),
            role=UserRole.CUSTOMER,
        )
        try:
            return await self.repo.create(user)
        except IntegrityError:
            # Two sign-ups with the same email at the same moment.
            raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN) from None

    async def login(self, data: LoginRequest) -> LoginResult:
        user = await self.repo.get_by_email(data.email.lower())
        password_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
        password_ok = verify_password(data.password, password_hash)

        # A disabled account gets the same answer as a wrong password.
        if user is None or not password_ok or not user.is_active:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                BAD_CREDENTIALS,
                headers={"WWW-Authenticate": "Bearer"},
            )
        refresh = self._issue_refresh(user.id, family_id=uuid.uuid4().hex)
        await self.tokens.commit()
        return LoginResult(self._access(user), refresh)

    async def refresh(self, refresh_token: str | None) -> LoginResult:
        """Swap a refresh cookie for a new access token and a new cookie (rotation)."""
        if not refresh_token:
            raise UnauthorizedError(SESSION_EXPIRED)
        stored = await self.tokens.refresh_for_update(token_digest(refresh_token))
        if stored is None:
            raise UnauthorizedError(SESSION_EXPIRED)
        if stored.revoked_at is not None:
            # This token was already swapped once: someone is replaying it.
            # Revoke the whole login so neither copy works any more.
            await self.tokens.revoke_family(stored.family_id)
            await self.tokens.commit()
            raise UnauthorizedError(SESSION_EXPIRED)
        user = await self.repo.get_by_id(stored.user_id)
        if stored.expires_at <= datetime.now(UTC) or user is None or not user.is_active:
            raise UnauthorizedError(SESSION_EXPIRED)

        stored.revoked_at = datetime.now(UTC)
        refresh = self._issue_refresh(user.id, family_id=stored.family_id)
        await self.tokens.commit()
        return LoginResult(self._access(user), refresh)

    async def logout(self, refresh_token: str | None) -> None:
        """End this login: its refresh token (and the rest of its family) stop working.
        The short-lived access token simply runs out."""
        if not refresh_token:
            return
        stored = await self.tokens.refresh_for_update(token_digest(refresh_token))
        if stored is not None:
            await self.tokens.revoke_family(stored.family_id)
            await self.tokens.commit()

    async def forgot_password(self, email: str, sender: EmailSender) -> None:
        """Email a one-time reset link. Says nothing about whether the account
        exists, so the endpoint can't be used to find registered emails."""
        user = await self.repo.get_by_email(email.lower())
        if user is None or not user.is_active:
            return
        settings = get_settings()
        token = new_opaque_token()
        self.tokens.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_digest(token),
                expires_at=datetime.now(UTC) + timedelta(minutes=settings.PASSWORD_RESET_MINUTES),
            )
        )
        await self.tokens.commit()
        link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={token}"
        await sender.send(
            EmailMessage(
                to=user.email,
                subject="Reset your Samity Khata password",
                body=(
                    f"Hello {user.name},\n\nUse this link to choose a new password. "
                    f"It works once, for {settings.PASSWORD_RESET_MINUTES} minutes:\n{link}\n\n"
                    "If you didn't ask for this, you can ignore this email."
                ),
            )
        )

    async def reset_password(self, token: str, new_password: str) -> None:
        stored = await self.tokens.reset_for_update(token_digest(token))
        if stored is None or stored.used_at is not None or stored.expires_at <= datetime.now(UTC):
            raise UnprocessableError(BAD_RESET_LINK)
        user = await self.repo.get_by_id(stored.user_id)
        if user is None or not user.is_active:
            raise UnprocessableError(BAD_RESET_LINK)
        user.password_hash = hash_password(new_password)
        stored.used_at = datetime.now(UTC)
        # Whoever might have the old password is logged out everywhere.
        await self.tokens.revoke_all_for_user(user.id)
        await self.tokens.commit()

    async def change_password(self, user: User, current: str, new: str) -> None:
        if not verify_password(current, user.password_hash):
            raise UnprocessableError("Current password is incorrect")
        user.password_hash = hash_password(new)
        await self.tokens.revoke_all_for_user(user.id)
        await self.tokens.commit()

    def _access(self, user: User) -> TokenResponse:
        return TokenResponse(
            access_token=create_access_token(user.id, user.role),
            expires_in=get_settings().JWT_EXPIRE_MINUTES * 60,
        )

    def _issue_refresh(self, user_id: int, *, family_id: str) -> str:
        token = new_opaque_token()
        self.tokens.add(
            RefreshToken(
                user_id=user_id,
                token_hash=token_digest(token),
                family_id=family_id,
                expires_at=datetime.now(UTC) + timedelta(days=get_settings().REFRESH_TOKEN_DAYS),
            )
        )
        return token
