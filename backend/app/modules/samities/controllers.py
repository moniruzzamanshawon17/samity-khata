from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.schemas import Page
from app.db.session import SessionDep
from app.modules.auth.dependencies import AdminUser, StaffUser, SuperAdminUser
from app.modules.samities.models import Samity
from app.modules.samities.repositories import SamityRepository
from app.modules.samities.schemas import SamityCreate, SamityRead, SamityUpdate
from app.modules.samities.services import SamityService

router = APIRouter(prefix="/samities", tags=["samities"])


def get_samity_service(session: SessionDep) -> SamityService:
    return SamityService(SamityRepository(session))


SamityServiceDep = Annotated[SamityService, Depends(get_samity_service)]


@router.get("", response_model=Page[SamityRead])
async def list_samities(
    user: StaffUser,
    service: SamityServiceDep,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
) -> Page[SamityRead]:
    return await service.list(user, page, size)


@router.get(
    "/{samity_id}",
    response_model=SamityRead,
    responses={404: {"description": "Samity not found"}},
)
async def get_samity(samity_id: int, user: StaffUser, service: SamityServiceDep) -> Samity:
    return await service.get(samity_id, user)


@router.post(
    "",
    response_model=SamityRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a samity (platform superadmin only)",
    responses={403: {"description": "Only the platform superadmin can add samities"}, 409: {"description": "A samity with this name already exists"}},
)
async def create_samity(
    data: SamityCreate, user: SuperAdminUser, service: SamityServiceDep
) -> Samity:
    return await service.create(data, user)


@router.patch(
    "/{samity_id}",
    response_model=SamityRead,
    responses={404: {"description": "Samity not found"}, 409: {"description": "Name taken"}},
)
async def update_samity(
    samity_id: int, data: SamityUpdate, user: AdminUser, service: SamityServiceDep
) -> Samity:
    return await service.update(samity_id, data, user)