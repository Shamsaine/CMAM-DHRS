from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.reference_data.schemas import (
    SetCreate,
    SetPatch,
    SetView,
    ValueCreate,
    ValuePatch,
    ValueView,
)
from cmam_dhrs.modules.reference_data.service import ReferenceService
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/reference-data",
    tags=["reference data"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return ReferenceService(db, settings)


Service = Annotated[ReferenceService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("/sets", response_model=Page[SetView])
async def sets(
    actor: CurrentUser, service: Service, pagination: Pagination, include_inactive: bool = False
):
    return await service.sets(actor, pagination, include_inactive)


@router.get("/sets/{set_code}", response_model=SetView)
async def detail(set_code: str, actor: CurrentUser, service: Service):
    return await service.detail(actor, set_code)


@router.post("/sets", response_model=SetView, status_code=201)
async def create_set(body: SetCreate, actor: CurrentUser, service: Service):
    return await service.create_set(actor, body)


@router.patch("/sets/{set_code}", response_model=SetView)
async def update_set(set_code: str, body: SetPatch, actor: CurrentUser, service: Service):
    return await service.update_set(actor, set_code, body)


@router.post("/sets/{set_code}/deactivate", response_model=SetView)
async def deactivate_set(set_code: str, actor: CurrentUser, service: Service):
    return await service.set_active(actor, set_code, False)


@router.post("/sets/{set_code}/reactivate", response_model=SetView)
async def reactivate_set(set_code: str, actor: CurrentUser, service: Service):
    return await service.set_active(actor, set_code, True)


@router.get("/sets/{set_code}/values", response_model=Page[ValueView])
async def values(
    set_code: str,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    include_inactive: bool = False,
):
    return await service.values(actor, set_code, pagination, include_inactive)


@router.post("/sets/{set_code}/values", response_model=ValueView, status_code=201)
async def create_value(set_code: str, body: ValueCreate, actor: CurrentUser, service: Service):
    return await service.create_value(actor, set_code, body)


@router.patch("/values/{value_id}", response_model=ValueView)
async def update_value(value_id: UUID, body: ValuePatch, actor: CurrentUser, service: Service):
    return await service.update_value(actor, value_id, body)


@router.post("/values/{value_id}/deactivate", response_model=ValueView)
async def deactivate_value(value_id: UUID, actor: CurrentUser, service: Service):
    return await service.value_active(actor, value_id, False)


@router.post("/values/{value_id}/reactivate", response_model=ValueView)
async def reactivate_value(value_id: UUID, actor: CurrentUser, service: Service):
    return await service.value_active(actor, value_id, True)
