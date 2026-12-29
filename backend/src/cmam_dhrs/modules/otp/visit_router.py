from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.visit_schemas import (
    OtpAbsenceCreate,
    OtpAbsenceRecorded,
    OtpAttendance,
    OtpVisitCorrection,
    OtpVisitCreate,
    OtpVisitDetail,
    OtpVisitFilters,
    OtpVisitPage,
)
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp",
    tags=["OTP follow-up visits"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpFollowUpVisitService(db, settings)


Service = Annotated[OtpFollowUpVisitService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.post("/admissions/{admission_id}/visits", response_model=OtpVisitDetail, status_code=201)
async def create(admission_id: UUID, body: OtpVisitCreate, actor: CurrentUser, service: Service):
    """Record one OTP follow-up card column. No outcome has any lifecycle effect."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/visits", response_model=OtpVisitPage)
async def listing(
    admission_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[OtpVisitFilters, Query()],
):
    return await service.list_for_admission(actor, admission_id, pagination, filters)


@router.get("/visits/{visit_id}", response_model=OtpVisitDetail)
async def detail(visit_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, visit_id)


@router.patch("/visits/{visit_id}", response_model=OtpVisitDetail)
async def correct(visit_id: UUID, body: OtpVisitCorrection, actor: CurrentUser, service: Service):
    """Correct a visit using the updated_at optimistic concurrency token."""
    return await service.correct(actor, visit_id, body)


@router.post(
    "/admissions/{admission_id}/absences", response_model=OtpAbsenceRecorded, status_code=201
)
async def record_absence(
    admission_id: UUID, body: OtpAbsenceCreate, actor: CurrentUser, service: Service
):
    """Record one "absent" column (Annex 6 "A= absent") as an ordinary visit. Nothing is
    created for a missed session, no count is compared and no exit is created."""
    return await service.record_absence(actor, admission_id, body)


@router.get("/admissions/{admission_id}/attendance", response_model=OtpAttendance)
async def attendance(admission_id: UUID, actor: CurrentUser, service: Service):
    """Plain attendance facts of one OTP admission, computed on read and never compared."""
    return await service.attendance(actor, admission_id)
