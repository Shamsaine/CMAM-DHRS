from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.dependencies import require_location_permission
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.locations.schemas import (
    LocationCreate,
    LocationPatch,
    LocationType,
    LocationView,
)
from cmam_dhrs.modules.locations.service import LocationService
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/locations",
    tags=["locations"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return LocationService(db, settings)


Service = Annotated[LocationService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("", response_model=Page[LocationView])
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    type: LocationType | None = None,
    parent_id: UUID | None = None,
    is_active: bool | None = None,
    search: Annotated[str | None, Query(max_length=150)] = None,
):
    return await service.listing(actor, pagination, type, parent_id, is_active, search)


@router.post("", response_model=LocationView, status_code=201)
async def create(body: LocationCreate, actor: CurrentUser, service: Service):
    return await service.create(actor, body)


@router.get(
    "/{location_id}",
    response_model=LocationView,
    dependencies=[Depends(require_location_permission("locations.read"))],
)
async def detail(location_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, location_id)


@router.patch("/{location_id}", response_model=LocationView)
async def update(location_id: UUID, body: LocationPatch, actor: CurrentUser, service: Service):
    return await service.update(actor, location_id, body)


@router.post("/{location_id}/deactivate", response_model=LocationView)
async def deactivate(location_id: UUID, actor: CurrentUser, service: Service):
    return await service.set_active(actor, location_id, False)


@router.post("/{location_id}/reactivate", response_model=LocationView)
async def reactivate(location_id: UUID, actor: CurrentUser, service: Service):
    return await service.set_active(actor, location_id, True)


@router.get("/{location_id}/children", response_model=Page[LocationView])
async def children(
    location_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    type: LocationType | None = None,
    is_active: bool | None = None,
):
    return await service.listing(
        actor, pagination, type_=type, is_active=is_active, root_id=location_id, relation="children"
    )


@router.get("/{location_id}/ancestors", response_model=Page[LocationView])
async def ancestors(
    location_id: UUID, actor: CurrentUser, service: Service, pagination: Pagination
):
    """Root-to-parent breadcrumbs, limited to ancestors the caller can read."""
    return await service.listing(actor, pagination, root_id=location_id, relation="ancestors")


@router.get("/{location_id}/descendants", response_model=Page[LocationView])
async def descendants(
    location_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    type: LocationType | None = None,
    is_active: bool | None = None,
):
    return await service.listing(
        actor,
        pagination,
        type_=type,
        is_active=is_active,
        root_id=location_id,
        relation="descendants",
    )
