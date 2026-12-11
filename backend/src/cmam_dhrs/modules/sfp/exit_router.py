from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.sfp.exit_schemas import SfpExitCorrection, SfpExitCreate, SfpExitDetail
from cmam_dhrs.modules.sfp.exits import SfpExitService
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/sfp",
    tags=["SFP exits"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return SfpExitService(db, settings)


Service = Annotated[SfpExitService, Depends(get_service)]


@router.post("/admissions/{admission_id}/exit", response_model=SfpExitDetail, status_code=201)
async def create(admission_id: UUID, body: SfpExitCreate, actor: CurrentUser, service: Service):
    """Record source-form discharge fields and end the linked SFP enrollment."""
    return await service.create(actor, admission_id, body)


@router.get("/admissions/{admission_id}/exit", response_model=SfpExitDetail)
async def by_admission(admission_id: UUID, actor: CurrentUser, service: Service):
    return await service.by_admission(actor, admission_id)


@router.get("/exits/{exit_id}", response_model=SfpExitDetail)
async def detail(exit_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, exit_id)


@router.patch("/exits/{exit_id}", response_model=SfpExitDetail)
async def correct(exit_id: UUID, body: SfpExitCorrection, actor: CurrentUser, service: Service):
    """Correct an exit using the updated_at optimistic concurrency token."""
    return await service.correct(actor, exit_id, body)
