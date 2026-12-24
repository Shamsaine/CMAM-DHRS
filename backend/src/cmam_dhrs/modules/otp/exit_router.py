from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.exit_schemas import (
    OtpAdmissionHistoryPage,
    OtpExitCorrection,
    OtpExitCreate,
    OtpExitDetail,
)
from cmam_dhrs.modules.otp.exits import OtpExitService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp",
    tags=["OTP exits and readmission"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpExitService(db, settings)


Service = Annotated[OtpExitService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post("/admissions/{admission_id}/exit", response_model=OtpExitDetail, status_code=201)
async def record_exit(
    admission_id: UUID, body: OtpExitCreate, actor: CurrentUser, service: Service
):
    """Record the Table 7.2 discharge chosen by staff; ends the OTP enrollment and, when no other
    enrollment of the Episode is active, closes the Episode. Nothing is derived or validated
    from measurements, visits or rule values."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/exit", response_model=OtpExitDetail)
async def exit_by_admission(admission_id: UUID, actor: CurrentUser, service: Service):
    return await service.by_admission(actor, admission_id)


@router.get("/exits/{exit_id}", response_model=OtpExitDetail)
async def exit_detail(exit_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, exit_id)


@router.patch("/exits/{exit_id}", response_model=OtpExitDetail)
async def correct_exit(
    exit_id: UUID, body: OtpExitCorrection, actor: CurrentUser, service: Service
):
    """Correct an exit with expected_updated_at. A corrected exit date also corrects the
    enrollment end date and, when this exit closed the Episode, its closure date. No undo."""
    return await service.correct(actor, exit_id, body)


@router.get("/patients/{patient_id}/admissions-history", response_model=OtpAdmissionHistoryPage)
async def admissions_history(
    patient_id: UUID, actor: CurrentUser, service: Service, pagination: Pagination
):
    """The Patient's OTP admissions the caller may read, newest first (facts only)."""
    return await service.history(actor, patient_id, pagination)
