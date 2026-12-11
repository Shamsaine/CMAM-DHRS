from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.sfp.intervention_schemas import (
    SfpInterventionCorrection,
    SfpInterventionCreate,
    SfpInterventionDetail,
    SfpInterventionFilters,
    SfpInterventionPage,
)
from cmam_dhrs.modules.sfp.interventions import SfpInterventionService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/sfp",
    tags=["SFP interventions"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return SfpInterventionService(db, settings)


Service = Annotated[SfpInterventionService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post(
    "/admissions/{admission_id}/interventions",
    response_model=SfpInterventionDetail,
    status_code=201,
)
async def create(
    admission_id: UUID, body: SfpInterventionCreate, actor: CurrentUser, service: Service
):
    """Record a source-form intervention as given or provided."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/interventions", response_model=SfpInterventionPage)
async def listing(
    admission_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[SfpInterventionFilters, Query()],
):
    return await service.list_for_admission(actor, admission_id, pagination, filters)


@router.get("/interventions/{record_id}", response_model=SfpInterventionDetail)
async def detail(record_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, record_id)


@router.patch("/interventions/{record_id}", response_model=SfpInterventionDetail)
async def correct(
    record_id: UUID,
    body: SfpInterventionCorrection,
    actor: CurrentUser,
    service: Service,
):
    """Correct the recorded event using an updated_at concurrency token."""
    return await service.correct(actor, record_id, body)
