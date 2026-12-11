from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.sfp.ration_schemas import (
    SfpRationIssueCorrection,
    SfpRationIssueCreate,
    SfpRationIssueDetail,
    SfpRationIssueFilters,
    SfpRationIssuePage,
)
from cmam_dhrs.modules.sfp.rations import SfpRationIssueService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/sfp",
    tags=["SFP ration issues"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return SfpRationIssueService(db, settings)


Service = Annotated[SfpRationIssueService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post(
    "/admissions/{admission_id}/ration-issues",
    response_model=SfpRationIssueDetail,
    status_code=201,
)
async def create(
    admission_id: UUID, body: SfpRationIssueCreate, actor: CurrentUser, service: Service
):
    """Record a ration item issue for an SFP beneficiary without stock side effects."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/ration-issues", response_model=SfpRationIssuePage)
async def listing(
    admission_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[SfpRationIssueFilters, Query()],
):
    return await service.list_for_admission(actor, admission_id, pagination, filters)


@router.get("/ration-issues/{record_id}", response_model=SfpRationIssueDetail)
async def detail(record_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, record_id)


@router.patch("/ration-issues/{record_id}", response_model=SfpRationIssueDetail)
async def correct(
    record_id: UUID,
    body: SfpRationIssueCorrection,
    actor: CurrentUser,
    service: Service,
):
    """Correct recorded quantity or distribution data with optimistic concurrency."""
    return await service.correct(actor, record_id, body)
