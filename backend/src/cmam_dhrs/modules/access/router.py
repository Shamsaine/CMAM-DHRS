from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends

from cmam_dhrs.modules.access.dependencies import AccessServiceDependency, require_permission
from cmam_dhrs.modules.access.schemas import (
    AccessView,
    AssignmentCreate,
    AssignmentView,
    PermissionReplacement,
    PermissionView,
    ReasonInput,
    RoleCreate,
    RoleDetail,
    RolePatch,
    RoleView,
)
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.auth.service import Principal
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/access",
    tags=["access"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
Pagination = Annotated[PaginationParams, Depends()]
RoleManager = Annotated[Principal, Depends(require_permission("access.roles.manage"))]
AssignmentManager = Annotated[Principal, Depends(require_permission("access.assignments.manage"))]


@router.get("/me", response_model=AccessView)
async def me(actor: CurrentUser, service: AccessServiceDependency):
    return await service.me(actor)


@router.get(
    "/permissions",
    response_model=Page[PermissionView],
    dependencies=[Depends(require_permission("access.permissions.read"))],
)
async def permissions(service: AccessServiceDependency, pagination: Pagination):
    return await service.permissions(pagination)


@router.get(
    "/roles",
    response_model=Page[RoleView],
    dependencies=[Depends(require_permission("access.roles.read"))],
)
async def roles(service: AccessServiceDependency, pagination: Pagination):
    return await service.roles(pagination)


@router.get(
    "/roles/{role_id}",
    response_model=RoleDetail,
    dependencies=[Depends(require_permission("access.roles.read"))],
)
async def role_detail(role_id: UUID, service: AccessServiceDependency):
    return await service.role_detail(role_id)


@router.post("/roles", response_model=RoleDetail, status_code=201)
async def create_role(body: RoleCreate, actor: RoleManager, service: AccessServiceDependency):
    return await service.create_role(actor, body)


@router.patch("/roles/{role_id}", response_model=RoleDetail)
async def update_role(
    role_id: UUID, body: RolePatch, actor: RoleManager, service: AccessServiceDependency
):
    return await service.update_role(actor, role_id, body)


@router.put("/roles/{role_id}/permissions", response_model=RoleDetail)
async def replace_permissions(
    role_id: UUID, body: PermissionReplacement, actor: RoleManager, service: AccessServiceDependency
):
    return await service.replace_permissions(actor, role_id, body.permission_codes)


@router.get(
    "/global-assignments",
    response_model=Page[AssignmentView],
    dependencies=[Depends(require_permission("access.assignments.read"))],
)
async def assignments(
    service: AccessServiceDependency,
    pagination: Pagination,
    user_id: UUID | None = None,
    role_id: UUID | None = None,
    status: Literal["active", "revoked"] | None = None,
):
    return await service.assignments(pagination, user_id, role_id, status)


@router.post("/global-assignments", response_model=AssignmentView, status_code=201)
async def assign(
    body: AssignmentCreate, actor: AssignmentManager, service: AccessServiceDependency
):
    return await service.assign(actor, body)


@router.post("/global-assignments/{assignment_id}/revoke", response_model=AssignmentView)
async def revoke(
    assignment_id: UUID,
    body: ReasonInput,
    actor: AssignmentManager,
    service: AccessServiceDependency,
):
    return await service.revoke(actor, assignment_id, body.reason)
