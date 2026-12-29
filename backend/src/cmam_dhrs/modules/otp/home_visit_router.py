from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.home_visit_schemas import (
    OtpFollowUpFilters,
    OtpFollowUpPage,
    OtpHomeVisitCancel,
    OtpHomeVisitCorrection,
    OtpHomeVisitCreate,
    OtpHomeVisitDetail,
    OtpHomeVisitFilters,
    OtpHomeVisitPage,
    OtpHomeVisitResult,
)
from cmam_dhrs.modules.otp.home_visits import OtpHomeVisitService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp",
    tags=["OTP follow-up list and home visits"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpHomeVisitService(db, settings)


Service = Annotated[OtpHomeVisitService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("/follow-up-list", response_model=OtpFollowUpPage)
async def follow_up_list(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[OtpFollowUpFilters, Query()],
):
    """Children with an active OTP enrollment in an open Episode, oldest attendance first.

    Plain recorded facts; every threshold is chosen by the caller. A count of 0 does not mean
    that the child attended: a missed session nobody recorded is not counted. Transferred
    children are never listed; missing patients come from GET /api/v1/transfers.
    """
    return await service.follow_up_list(actor, pagination, filters)


@router.post(
    "/admissions/{admission_id}/home-visits", response_model=OtpHomeVisitDetail, status_code=201
)
async def create_home_visit(
    admission_id: UUID, body: OtpHomeVisitCreate, actor: CurrentUser, service: Service
):
    """Request a home visit, or record one already made (with the result fields) in one step.
    Changes no enrollment, exit, transfer or visit."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/home-visits", response_model=OtpHomeVisitPage)
async def admission_home_visits(
    admission_id: UUID, actor: CurrentUser, service: Service, pagination: Pagination
):
    return await service.for_admission(actor, admission_id, pagination)


@router.get("/home-visits", response_model=OtpHomeVisitPage)
async def list_home_visits(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[OtpHomeVisitFilters, Query()],
):
    return await service.list(actor, pagination, filters)


@router.get("/home-visits/{home_visit_id}", response_model=OtpHomeVisitDetail)
async def home_visit_detail(home_visit_id: UUID, actor: CurrentUser, service: Service):
    """The home visit with the current primary caregiver's name and phone (read live)."""
    return await service.detail(actor, home_visit_id)


@router.post("/home-visits/{home_visit_id}/result", response_model=OtpHomeVisitDetail)
async def record_home_visit_result(
    home_visit_id: UUID, body: OtpHomeVisitResult, actor: CurrentUser, service: Service
):
    return await service.record_result(actor, home_visit_id, body)


@router.post("/home-visits/{home_visit_id}/cancel", response_model=OtpHomeVisitDetail)
async def cancel_home_visit(
    home_visit_id: UUID, body: OtpHomeVisitCancel, actor: CurrentUser, service: Service
):
    return await service.cancel(actor, home_visit_id, body)


@router.patch("/home-visits/{home_visit_id}", response_model=OtpHomeVisitDetail)
async def correct_home_visit(
    home_visit_id: UUID, body: OtpHomeVisitCorrection, actor: CurrentUser, service: Service
):
    """Correct with expected_updated_at; the status and the admission are not correctable."""
    return await service.correct(actor, home_visit_id, body)
