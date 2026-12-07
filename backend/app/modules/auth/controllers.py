from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response, status

from app.core.config import get_settings
from app.core.ratelimit import RateLimit
from app.db.session import SessionDep
from app.integrations.notify import EmailSender, get_email_sender
from app.modules.auth.dependencies import CurrentUser
from app.modules.auth.models import User
from app.modules.auth.repositories import TokenRepository, UserRepository
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserRead,
)
from app.modules.auth.services import AuthService, LoginResult

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "sk_refresh"
# The cookie is only sent to the auth routes, not with every API call.
REFRESH_COOKIE_PATH = "/api/v1/auth"


def get_auth_service(session: SessionDep) -> AuthService:
    return AuthService(UserRepository(session), TokenRepository(session))


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def _with_refresh_cookie(response: Response, result: LoginResult) -> TokenResponse:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        result.refresh_token,
        max_age=settings.REFRESH_TOKEN_DAYS * 24 * 3600,
        httponly=True,  # JavaScript can't read it, so an XSS bug can't steal it
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=REFRESH_COOKIE_PATH,
    )
    return result.tokens


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(RateLimit("register", 3, 60))],
    responses={409: {"description": "Email is already registered"}, 429: {"description": "Too many sign-ups"}},
)
async def register(data: RegisterRequest, service: AuthServiceDep) -> User:
    return await service.register(data)


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(RateLimit("login", 5, 60))],
    responses={401: {"description": "Incorrect email or password"}, 429: {"description": "Too many attempts"}},
)
async def login(data: LoginRequest, response: Response, service: AuthServiceDep) -> TokenResponse:
    """Returns a 15-minute access token, and sets a refresh cookie (httpOnly)."""
    return _with_refresh_cookie(response, await service.login(data))


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(RateLimit("refresh", 30, 60))],
    responses={401: {"description": "No valid refresh cookie; log in again"}},
)
async def refresh(response: Response, service: AuthServiceDep, sk_refresh: RefreshCookie = None) -> TokenResponse:
    """Swap the refresh cookie for a new access token. The cookie is rotated."""
    return _with_refresh_cookie(response, await service.refresh(sk_refresh))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(service: AuthServiceDep, sk_refresh: RefreshCookie = None) -> Response:
    await service.logout(sk_refresh)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    return response


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(RateLimit("password-forgot", 3, 3600))],
    responses={429: {"description": "Too many requests"}},
)
async def forgot_password(
    data: ForgotPasswordRequest,
    service: AuthServiceDep,
    sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> dict[str, str]:
    """Always 202, whether or not the email is registered."""
    await service.forgot_password(data.email, sender)
    return {"detail": "If that email is registered, a reset link is on its way"}


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(RateLimit("password-reset", 10, 3600))],
    responses={422: {"description": "Invalid or expired link, or weak password"}},
)
async def reset_password(data: ResetPasswordRequest, service: AuthServiceDep) -> Response:
    await service.reset_password(data.token, data.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password/change",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={422: {"description": "Current password is wrong"}},
)
async def change_password(data: ChangePasswordRequest, user: CurrentUser, service: AuthServiceDep) -> Response:
    """Change your own password. Logs out your other sessions."""
    await service.change_password(user, data.current_password, data.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/me",
    response_model=UserRead,
    responses={401: {"description": "Invalid or expired token"}},
)
async def me(user: CurrentUser) -> User:
    return user
