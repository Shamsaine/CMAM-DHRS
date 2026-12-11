from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.sfp.schemas import (
    SfpAdmissionCorrection,
    SfpAdmissionCreate,
    SfpAdmissionDetail,
    SfpAdmissionFilters,
    SfpAdmissionPage,
)
from cmam_dhrs.modules.sfp.service import SfpAdmissionService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/sfp/admissions",
    tags=["SFP admissions"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return SfpAdmissionService(db, settings)


Service = Annotated[SfpAdmissionService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post("", response_model=SfpAdmissionDetail, status_code=201)
async def create(body: SfpAdmissionCreate, actor: CurrentUser, service: Service):
    """Create an SFP admission for an existing, read-visible Patient."""
    return await service.create(actor, body)


@router.get("", response_model=SfpAdmissionPage)
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[SfpAdmissionFilters, Query()],
):
    return await service.list(actor, pagination, filters)


@router.get("/{admission_id}", response_model=SfpAdmissionDetail)
async def detail(admission_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, admission_id)


@router.patch("/{admission_id}", response_model=SfpAdmissionDetail)
async def correct(
    admission_id: UUID,
    body: SfpAdmissionCorrection,
    actor: CurrentUser,
    service: Service,
):
    return await service.correct(actor, admission_id, body)
