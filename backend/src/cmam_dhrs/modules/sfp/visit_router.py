from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.sfp.visit_schemas import (
    SfpFollowUpVisitCorrection,
    SfpFollowUpVisitCreate,
    SfpFollowUpVisitDetail,
    SfpFollowUpVisitFilters,
    SfpFollowUpVisitPage,
)
from cmam_dhrs.modules.sfp.visits import SfpFollowUpVisitService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/sfp",
    tags=["SFP follow-up visits"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return SfpFollowUpVisitService(db, settings)


Service = Annotated[SfpFollowUpVisitService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post(
    "/admissions/{admission_id}/visits", response_model=SfpFollowUpVisitDetail, status_code=201
)
async def create(
    admission_id: UUID,
    body: SfpFollowUpVisitCreate,
    actor: CurrentUser,
    service: Service,
):
    """Record an anthropometric follow-up observation for an existing SFP admission."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/visits", response_model=SfpFollowUpVisitPage)
async def listing(
    admission_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[SfpFollowUpVisitFilters, Query()],
):
    """Return this admission's visit history and untouched admission baseline measurements."""
    return await service.list_for_admission(actor, admission_id, pagination, filters)


@router.get("/visits/{visit_id}", response_model=SfpFollowUpVisitDetail)
async def detail(visit_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, visit_id)


@router.patch("/visits/{visit_id}", response_model=SfpFollowUpVisitDetail)
async def correct(
    visit_id: UUID,
    body: SfpFollowUpVisitCorrection,
    actor: CurrentUser,
    service: Service,
):
    """Correct a visit using an updated_at concurrency token and an audit event."""
    return await service.correct(actor, visit_id, body)
