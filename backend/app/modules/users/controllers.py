from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.schemas import Page
from app.db.session import SessionDep
from app.modules.auth.dependencies import AdminUser
from app.modules.auth.models import User
from app.modules.auth.repositories import TokenRepository, UserRepository
from app.modules.auth.schemas import UserRead
from app.modules.users.schemas import UserCreate, UserUpdate
from app.modules.users.services import UserService

router = APIRouter(prefix="/users", tags=["users"])


def get_user_service(session: SessionDep) -> UserService:
    return UserService(UserRepository(session), TokenRepository(session))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


@router.get("", response_model=Page[UserRead])
async def list_users(
    actor: AdminUser,
    service: UserServiceDep,
    q: str | None = Query(None, min_length=1, max_length=100, description="Search name or email"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
) -> Page[UserRead]:
    """Logins that belong to your samity: admins, collectors and linked members."""
    return await service.list(actor, q=q, page=page, size=size)


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email is already registered"}},
)
async def create_user(data: UserCreate, actor: AdminUser, service: UserServiceDep) -> User:
    """Add an admin or a collector (staff) to your samity."""
    return await service.create(actor, data)


@router.patch(
    "/{user_id}",
    response_model=UserRead,
    responses={404: {"description": "User not found"}, 422: {"description": "Can't change yourself"}},
)
async def update_user(user_id: int, data: UserUpdate, actor: AdminUser, service: UserServiceDep) -> User:
    """Rename, change between admin and staff, or disable/enable a login."""
    return await service.update(actor, user_id, data)
