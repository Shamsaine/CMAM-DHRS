from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.schemas import (
    OtpAdmissionCorrection,
    OtpAdmissionCreate,
    OtpAdmissionDetail,
    OtpAdmissionFilters,
    OtpAdmissionPage,
    OtpAdmissionResponse,
)
from cmam_dhrs.modules.otp.service import OtpAdmissionService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp/admissions",
    tags=["OTP admissions"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpAdmissionService(db, settings)


Service = Annotated[OtpAdmissionService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post("", response_model=OtpAdmissionDetail, status_code=201)
async def create(body: OtpAdmissionCreate, actor: CurrentUser, service: Service):
    """Admit an existing, read-visible Patient to the outpatient_care component (OTP)."""
    return await service.create(actor, body)


@router.get("", response_model=OtpAdmissionPage)
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[OtpAdmissionFilters, Query()],
):
    """List OTP admissions limited to the actor's Patient visibility and OTP read scope."""
    return await service.list(actor, pagination, filters)


@router.get("/{admission_id}", response_model=OtpAdmissionResponse)
async def detail(admission_id: UUID, actor: CurrentUser, service: Service):
    """Admission detail; holders of otp.exits.read at the site also get its exit summary."""
    return await service.detail(actor, admission_id)


@router.patch("/{admission_id}", response_model=OtpAdmissionResponse)
async def correct(
    admission_id: UUID, body: OtpAdmissionCorrection, actor: CurrentUser, service: Service
):
    """Correct OTP admission details using the updated_at optimistic concurrency token."""
    return await service.correct(actor, admission_id, body)
