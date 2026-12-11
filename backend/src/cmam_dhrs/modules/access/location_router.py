from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.location_service import LocationAssignmentService
from cmam_dhrs.modules.access.schemas import (
    LocationAssignmentCreate,
    LocationAssignmentView,
    ReasonInput,
)
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/access/location-assignments",
    tags=["access"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return LocationAssignmentService(db, settings)


Service = Annotated[LocationAssignmentService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("", response_model=Page[LocationAssignmentView])
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    user_id: UUID | None = None,
    role_id: UUID | None = None,
    location_id: UUID | None = None,
    status: Literal["active", "revoked"] | None = None,
):
    return await service.listing(actor, pagination, user_id, role_id, location_id, status)


@router.post("", response_model=LocationAssignmentView, status_code=201)
async def assign(body: LocationAssignmentCreate, actor: CurrentUser, service: Service):
    return await service.assign_location(actor, body)


@router.post("/{assignment_id}/revoke", response_model=LocationAssignmentView)
async def revoke(assignment_id: UUID, body: ReasonInput, actor: CurrentUser, service: Service):
    return await service.revoke_location(actor, assignment_id, body.reason)
