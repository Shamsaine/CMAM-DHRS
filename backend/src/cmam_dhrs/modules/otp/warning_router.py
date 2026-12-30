"""Read-only weight-for-height lookup and OTP warnings (Stage 18). Nothing is written."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.warning_schemas import OtpWarnings, WfhLookup, WfhQuery
from cmam_dhrs.modules.otp.warning_service import OtpWarningService
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp",
    tags=["OTP advisory warnings"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpWarningService(db, settings)


Service = Annotated[OtpWarningService, Depends(get_service)]


@router.get("/weight-for-height", response_model=WfhLookup)
async def weight_for_height(
    query: Annotated[WfhQuery, Query()], actor: CurrentUser, service: Service
):
    """The band read from the printed 2010 Annex 14 table (P32-P34). No patient id is taken,
    no z-score is calculated and nothing is recorded."""
    return await service.weight_for_height(actor, query)


@router.get("/admissions/{admission_id}/warnings", response_model=OtpWarnings)
async def warnings(admission_id: UUID, actor: CurrentUser, service: Service):
    """Provisional guideline checks of one OTP admission's recorded data, computed on read.
    Staff decide; nothing is recorded, changed, requested or audited (P31-P46)."""
    return await service.warnings(actor, admission_id)
