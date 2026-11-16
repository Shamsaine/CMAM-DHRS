from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.audit.query import AuditQueryService
from cmam_dhrs.modules.audit.schemas import AuditFilters, AuditView
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/audit/events",
    tags=["audit"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return AuditQueryService(db, settings)


Service = Annotated[AuditQueryService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("", response_model=Page[AuditView])
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[AuditFilters, Query()],
):
    return await service.listing(actor, pagination, filters)


@router.get("/{event_id}", response_model=AuditView)
async def detail(event_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, event_id)
