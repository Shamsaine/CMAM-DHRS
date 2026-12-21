from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.assessment_schemas import (
    OtpAssessmentCorrection,
    OtpAssessmentCreate,
    OtpAssessmentResponse,
)
from cmam_dhrs.modules.otp.assessments import OtpAssessmentService
from cmam_dhrs.modules.otp.treatment_schemas import (
    OtpTreatmentCorrection,
    OtpTreatmentCreate,
    OtpTreatmentDetail,
    OtpTreatmentFilters,
    OtpTreatmentPage,
)
from cmam_dhrs.modules.otp.treatments import OtpTreatmentService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp",
    tags=["OTP assessments and treatments"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_assessments(db: DatabaseSession, settings: SettingsDependency):
    return OtpAssessmentService(db, settings)


def get_treatments(db: DatabaseSession, settings: SettingsDependency):
    return OtpTreatmentService(db, settings)


Assessments = Annotated[OtpAssessmentService, Depends(get_assessments)]
Treatments = Annotated[OtpTreatmentService, Depends(get_treatments)]
Pagination = Annotated[PaginationParams, Depends()]
HIV_NOTE = (
    " HIV test date and result, ART and cotrimoxazole prophylaxis are returned only to holders of"
    " otp.hiv_status.read at the site; otherwise the keys are omitted and hiv_status_visible is"
    " false."
)


@router.post(
    "/admissions/{admission_id}/assessment",
    response_model=OtpAssessmentResponse,
    status_code=201,
)
async def create_assessment(
    admission_id: UUID, body: OtpAssessmentCreate, actor: CurrentUser, service: Assessments
):
    """Record the Nigerian card's admission history and examination (one per admission)."""
    return await service.create(actor, admission_id, body)


create_assessment.__doc__ += HIV_NOTE


@router.get("/admissions/{admission_id}/assessment", response_model=OtpAssessmentResponse)
async def assessment_detail(admission_id: UUID, actor: CurrentUser, service: Assessments):
    """Read the admission assessment."""
    return await service.detail(actor, admission_id)


assessment_detail.__doc__ += HIV_NOTE


@router.patch("/admissions/{admission_id}/assessment", response_model=OtpAssessmentResponse)
async def correct_assessment(
    admission_id: UUID, body: OtpAssessmentCorrection, actor: CurrentUser, service: Assessments
):
    """Correct the assessment using the updated_at optimistic concurrency token."""
    return await service.correct(actor, admission_id, body)


correct_assessment.__doc__ += HIV_NOTE


@router.post(
    "/admissions/{admission_id}/treatments", response_model=OtpTreatmentDetail, status_code=201
)
async def create_treatment(
    admission_id: UUID, body: OtpTreatmentCreate, actor: CurrentUser, service: Treatments
):
    """Record one treatment as written on the card. Doses are never calculated or checked."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/treatments", response_model=OtpTreatmentPage)
async def treatment_listing(
    admission_id: UUID,
    actor: CurrentUser,
    service: Treatments,
    pagination: Pagination,
    filters: Annotated[OtpTreatmentFilters, Query()],
):
    """List treatment records; HIV-sensitive ones are left out without otp.hiv_status.read."""
    return await service.list_for_admission(actor, admission_id, pagination, filters)


@router.get("/treatments/{treatment_id}", response_model=OtpTreatmentDetail)
async def treatment_detail(treatment_id: UUID, actor: CurrentUser, service: Treatments):
    return await service.detail(actor, treatment_id)


@router.patch("/treatments/{treatment_id}", response_model=OtpTreatmentDetail)
async def correct_treatment(
    treatment_id: UUID, body: OtpTreatmentCorrection, actor: CurrentUser, service: Treatments
):
    """Correct a treatment record using the updated_at optimistic concurrency token."""
    return await service.correct(actor, treatment_id, body)
