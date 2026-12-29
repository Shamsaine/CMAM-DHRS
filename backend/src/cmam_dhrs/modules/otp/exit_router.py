from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.defaulters import OtpDefaulterService
from cmam_dhrs.modules.otp.exit_schemas import (
    OtpAdmissionHistoryPage,
    OtpDeathReportCorrection,
    OtpDeathReportCreate,
    OtpDeathReportWithdrawal,
    OtpDefaulterFilters,
    OtpDefaulterPage,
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


def get_defaulter_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpDefaulterService(db, settings)


Defaulters = Annotated[OtpDefaulterService, Depends(get_defaulter_service)]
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


@router.get("/defaulters", response_model=OtpDefaulterPage)
async def defaulters(
    actor: CurrentUser,
    service: Defaulters,
    pagination: Pagination,
    filters: Annotated[OtpDefaulterFilters, Query()],
):
    """Defaulter exits the caller may read, newest first (facts only; no window comparison)."""
    return await service.defaulters(actor, pagination, filters)


@router.post("/exits/{exit_id}/death-report", response_model=OtpExitDetail, status_code=201)
async def record_death_report(
    exit_id: UUID, body: OtpDeathReportCreate, actor: CurrentUser, service: Defaulters
):
    """An unconfirmed defaulter later found to have died (2016 p.80). The exit, enrollment,
    Episode and Patient do not change."""
    return await service.record_death_report(actor, exit_id, body)


@router.patch("/exits/{exit_id}/death-report", response_model=OtpExitDetail)
async def correct_death_report(
    exit_id: UUID, body: OtpDeathReportCorrection, actor: CurrentUser, service: Defaulters
):
    return await service.correct_death_report(actor, exit_id, body)


@router.post("/exits/{exit_id}/death-report/withdraw", response_model=OtpExitDetail)
async def withdraw_death_report(
    exit_id: UUID, body: OtpDeathReportWithdrawal, actor: CurrentUser, service: Defaulters
):
    """Withdraw a death report recorded in error; it stays readable on the exit detail."""
    return await service.withdraw_death_report(actor, exit_id, body)
