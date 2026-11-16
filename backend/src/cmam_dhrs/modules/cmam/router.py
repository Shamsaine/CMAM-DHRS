from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.cmam.schemas import (
    ComponentView,
    EnrollmentPage,
    EpisodeDetail,
    EpisodePage,
)
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/cmam",
    tags=["CMAM programme"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404)},
)


def get_service(db: DatabaseSession):
    return CmamService(db)


Service = Annotated[CmamService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("/components", response_model=list[ComponentView])
async def components(actor: CurrentUser, service: Service):
    return await service.components()


@router.get("/episodes/{episode_id}", response_model=EpisodeDetail)
async def episode_detail(
    episode_id: UUID,
    actor: CurrentUser,
    service: Service,
    db: DatabaseSession,
    settings: SettingsDependency,
):
    return await service.episode_detail(AccessService(db, settings), actor.user.id, episode_id)


@router.get("/episodes/{episode_id}/enrollments", response_model=EnrollmentPage)
async def episode_enrollments(
    episode_id: UUID,
    actor: CurrentUser,
    service: Service,
    db: DatabaseSession,
    pagination: Pagination,
    settings: SettingsDependency,
):
    return await service.enrollment_page(
        AccessService(db, settings), actor.user.id, episode_id, pagination
    )


patient_episode_router = APIRouter(
    prefix="/patients",
    tags=["CMAM programme"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404)},
)


@patient_episode_router.get("/{patient_id}/cmam-episodes", response_model=EpisodePage)
async def patient_episodes(
    patient_id: UUID,
    actor: CurrentUser,
    service: Service,
    db: DatabaseSession,
    pagination: Pagination,
    settings: SettingsDependency,
):
    return await service.episode_page(
        AccessService(db, settings), actor.user.id, patient_id, pagination
    )
