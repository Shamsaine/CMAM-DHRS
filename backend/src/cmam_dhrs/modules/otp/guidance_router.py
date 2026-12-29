from typing import Annotated

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.otp.guidance import OtpGuidance, OtpGuidanceService
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/otp/guidance",
    tags=["OTP guidance (read-only hints)"],
    responses={code: {"model": ErrorResponse} for code in (401, 403)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return OtpGuidanceService(db, settings)


Service = Annotated[OtpGuidanceService, Depends(get_service)]


@router.get("/exit", response_model=OtpGuidance)
async def exit_guidance(actor: CurrentUser, service: Service):
    """Provisional guideline values for the exit form, verbatim; never applied to a child."""
    return await service.guidance(actor, "exit")


@router.get("/readmission", response_model=OtpGuidance)
async def readmission_guidance(actor: CurrentUser, service: Service):
    """Provisional guideline values for readmission, verbatim; never applied to a child."""
    return await service.guidance(actor, "readmission")


@router.get("/transfer", response_model=OtpGuidance)
async def transfer_guidance(actor: CurrentUser, service: Service):
    """Provisional referral and missing-patient values, verbatim; never applied to a child."""
    return await service.guidance(actor, "transfer")


@router.get("/follow-up", response_model=OtpGuidance)
async def follow_up_guidance(actor: CurrentUser, service: Service):
    """Provisional absence, defaulter, home-visit and missing-patient values, verbatim; never
    applied to a child."""
    return await service.guidance(actor, "follow-up")
