from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.cmam.schemas import (
    ComponentView,
    EnrollmentPage,
    EpisodeClose,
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
CLOSE_RESPONSES = {code: {"model": ErrorResponse} for code in (400, 409)}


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


@router.post(
    "/episodes/{episode_id}/close", response_model=EpisodeDetail, responses=CLOSE_RESPONSES
)
async def close_episode(
    episode_id: UUID,
    body: EpisodeClose,
    actor: CurrentUser,
    service: Service,
    db: DatabaseSession,
    settings: SettingsDependency,
):
    """Close an Episode that has no active enrollment (for example one left open by an SFP
    exit). Requires cmam.episodes.close at the Episode's opened location or at one of its
    enrollments' service locations. closed_on may not precede any enrollment end date."""
    return await service.close_episode_manually(
        AccessService(db, settings), actor, episode_id, body.closed_on
    )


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
