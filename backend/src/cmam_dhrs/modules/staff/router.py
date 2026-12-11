from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.dependencies import require_permission
from cmam_dhrs.modules.access.schemas import ReasonInput
from cmam_dhrs.modules.auth.models import AccountStatus
from cmam_dhrs.modules.auth.service import Principal
from cmam_dhrs.modules.staff.schemas import StaffCreate, StaffPatch, StaffView
from cmam_dhrs.modules.staff.service import StaffService
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/staff",
    tags=["staff"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)


def get_staff_service(db: DatabaseSession, settings: SettingsDependency):
    return StaffService(db, settings)


StaffServiceDependency = Annotated[StaffService, Depends(get_staff_service)]
StaffCreator = Annotated[Principal, Depends(require_permission("staff.create"))]
StaffUpdater = Annotated[Principal, Depends(require_permission("staff.update"))]
StaffAdministrator = Annotated[Principal, Depends(require_permission("staff.deactivate"))]


@router.get(
    "", response_model=Page[StaffView], dependencies=[Depends(require_permission("staff.read"))]
)
async def listing(
    service: StaffServiceDependency,
    pagination: Annotated[PaginationParams, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    email: Annotated[str | None, Query(max_length=320)] = None,
    status: AccountStatus | None = None,
    staff_identifier: Annotated[str | None, Query(max_length=100)] = None,
):
    return await service.listing(
        pagination, search=search, email=email, status=status, staff_identifier=staff_identifier
    )


@router.get(
    "/{staff_id}",
    response_model=StaffView,
    dependencies=[Depends(require_permission("staff.read"))],
)
async def detail(staff_id: UUID, service: StaffServiceDependency):
    return await service.detail(staff_id)


@router.post("", response_model=StaffView, status_code=201)
async def create(body: StaffCreate, actor: StaffCreator, service: StaffServiceDependency):
    return await service.create(actor, body)


@router.patch("/{staff_id}", response_model=StaffView)
async def update(
    staff_id: UUID, body: StaffPatch, actor: StaffUpdater, service: StaffServiceDependency
):
    return await service.update(actor, staff_id, body)


@router.post("/{staff_id}/disable", response_model=StaffView)
async def disable(
    staff_id: UUID, body: ReasonInput, actor: StaffAdministrator, service: StaffServiceDependency
):
    # Reason is validated but deliberately not logged; durable business auditing is deferred.
    return await service.disable(actor, staff_id)


@router.post("/{staff_id}/reactivate", response_model=StaffView)
async def reactivate(staff_id: UUID, actor: StaffAdministrator, service: StaffServiceDependency):
    return await service.reactivate(actor, staff_id)
