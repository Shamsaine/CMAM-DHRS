import logging
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import delete, false, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.core.config import Settings
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.models import GlobalRoleAssignment, Permission, Role, RolePermission
from cmam_dhrs.modules.access.permissions import PERMISSIONS, SYSTEM_ADMINISTRATOR
from cmam_dhrs.modules.access.repository import AccessRepository
from cmam_dhrs.modules.access.schemas import (
    AccessView,
    AssignmentCreate,
    AssignmentView,
    EffectiveRole,
    PermissionView,
    RoleCreate,
    RoleDetail,
    RolePatch,
    RoleView,
)
from cmam_dhrs.modules.audit.events import EventCode, Source
from cmam_dhrs.modules.audit.service import AuditContext, AuditService
from cmam_dhrs.modules.auth.models import AccountStatus
from cmam_dhrs.modules.auth.repository import AuthRepository
from cmam_dhrs.modules.auth.schemas import normalize_email
from cmam_dhrs.modules.auth.service import AuthService, Principal
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

logger = logging.getLogger(__name__)


def access_error(code: str, message: str, status: int = 409):
    return ApplicationError(code, message, status_code=status)


def access_event(event: str, actor_id: UUID, target_id: UUID):
    logger.info(event, extra={"actor_account_id": str(actor_id), "target_id": str(target_id)})


class AccessService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.audit = AuditService(db)
        self.settings = settings
        self.repo = AccessRepository(db)

    async def get_effective_permissions(
        self, user_id: UUID, location_id: UUID | None = None
    ) -> list[str]:
        async with self.db.begin():
            return [
                code
                for code in await self.repo.effective_permissions(user_id, location_id)
                if code in PERMISSIONS
            ]

    async def has_permission(
        self, user_id: UUID, code: str, location_id: UUID | None = None
    ) -> bool:
        return code in PERMISSIONS and code in await self.get_effective_permissions(
            user_id, location_id
        )

    async def require(self, user_id: UUID, code: str, location_id: UUID | None = None) -> None:
        if code not in PERMISSIONS or code not in await self.repo.effective_permissions(
            user_id, location_id
        ):
            logger.info(
                "LOCATION_AUTHZ_DENIED" if location_id else "AUTHZ_DENIED",
                extra={
                    "actor_account_id": str(user_id),
                    "target_id": str(location_id) if location_id else None,
                },
            )
            raise access_error("AUTHZ_PERMISSION_DENIED", "Permission denied.", 403)

    async def authorize(self, actor: Principal, code: str, location_id: UUID | None = None) -> None:
        async with self.db.begin():
            await self.require(actor.user.id, code, location_id)

    @asynccontextmanager
    async def administrative_actor(self, actor: Principal):
        """Serialize mutations, then revalidate authentication and permission before writing."""
        async with self.db.begin():
            await self.repo.administration_lock()
            await AuthService(self.db, self.settings).lock_principal(actor)
            yield

    @asynccontextmanager
    async def scoped_mutation(self, actor: Principal):
        """Domain writes share the RBAC guard; administrative changes hold it exclusively."""
        async with self.db.begin():
            await self.repo.administration_lock(shared=True)
            await AuthService(self.db, self.settings).lock_principal(actor)
            yield

    @asynccontextmanager
    async def administration(
        self, actor: Principal, permission: str, location_id: UUID | None = None
    ):
        async with self.administrative_actor(actor):
            await self.require(actor.user.id, permission, location_id)
            yield

    async def scope_filter(self, user_id: UUID, code: str, column, *, allow_empty=False):
        """Caller owns transaction. Apply this predicate before counting/pagination."""
        if code not in PERMISSIONS:
            await self.require(user_id, code)
        if code in await self.repo.effective_permissions(user_id):
            return true()
        if not await self.db.scalar(self.repo.scope_roots(user_id, code).limit(1)):
            if allow_empty:
                return false()
            await self.require(user_id, code)
        visible = self.repo.visible_locations(user_id, code)
        return column.in_(select(visible.c.id))

    async def protect_last_admin(self, user_id: UUID) -> None:
        """Caller holds administration_lock before account disable or admin revocation."""
        administrators = await self.repo.active_admin_ids()
        if user_id in administrators and len(administrators) == 1:
            raise access_error(
                "ACCESS_LAST_SYSTEM_ADMIN",
                "The final active system administrator must remain enabled and assigned.",
            )

    async def me(self, actor: Principal) -> AccessView:
        async with self.db.begin():
            return AccessView(
                user_id=actor.user.id,
                location_scopes=await self.repo.effective_scopes(actor.user.id),
                global_roles=[
                    EffectiveRole.model_validate(role)
                    for role in await self.repo.effective_roles(actor.user.id)
                ],
                permissions=[
                    code
                    for code in await self.repo.effective_permissions(actor.user.id)
                    if code in PERMISSIONS
                ],
            )

    async def permissions(self, pagination: PaginationParams):
        async with self.db.begin():
            return await self.repo.page(
                select(Permission).order_by(Permission.code), pagination, PermissionView
            )

    async def roles(self, pagination: PaginationParams):
        async with self.db.begin():
            return await self.repo.page(select(Role).order_by(Role.code), pagination, RoleView)

    async def _role(self, role_id: UUID):
        role = await self.repo.role(role_id)
        if role is None:
            raise access_error("ACCESS_ROLE_NOT_FOUND", "Role not found.", 404)
        return role

    async def _detail(self, role: Role):
        return RoleDetail(
            **RoleView.model_validate(role).model_dump(),
            permission_codes=await self.repo.role_permissions(role.id),
        )

    async def role_detail(self, role_id: UUID):
        async with self.db.begin():
            return await self._detail(await self._role(role_id))

    def _editable(self, role: Role):
        if role.is_system:
            raise access_error(
                "ACCESS_SYSTEM_ROLE_PROTECTED",
                "System roles and their permissions are code-controlled.",
            )

    async def create_role(self, actor: Principal, body: RoleCreate):
        async with self.administration(actor, "access.roles.manage"):
            if await self.repo.role_by_code(body.code):
                raise access_error("ACCESS_ROLE_EXISTS", "Role code already exists.")
            role = Role(**body.model_dump(), is_system=False, is_active=True)
            self.db.add(role)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.ROLE_CREATED,
                actor_user_id=actor.user.id,
                resource_type="role",
                resource_id=role.id,
                details={"role_code": role.code},
            )
            result = await self._detail(role)
        access_event("ROLE_CREATED", actor.user.id, role.id)
        return result

    async def update_role(self, actor: Principal, role_id: UUID, body: RolePatch):
        async with self.administration(actor, "access.roles.manage"):
            role = await self._role(role_id)
            self._editable(role)
            changes = body.model_dump(exclude_unset=True)
            if changes.get(
                "scope_mode", role.scope_mode
            ) != role.scope_mode and await self.repo.has_assignment_history(role_id):
                raise access_error(
                    "ACCESS_ROLE_SCOPE_INVALID",
                    "A role with assignment history cannot change scope mode.",
                )
            was_active = role.is_active
            for key, value in changes.items():
                setattr(role, key, value)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.ROLE_UPDATED,
                actor_user_id=actor.user.id,
                resource_type="role",
                resource_id=role.id,
                details={"role_code": role.code, "changed_fields": sorted(changes)},
            )
            if role.is_active != was_active:
                await self.audit.record_event(
                    EventCode.ROLE_REACTIVATED if role.is_active else EventCode.ROLE_DEACTIVATED,
                    actor_user_id=actor.user.id,
                    resource_type="role",
                    resource_id=role.id,
                    details={"role_code": role.code},
                )
            result = await self._detail(role)
        access_event("ROLE_UPDATED", actor.user.id, role_id)
        return result

    async def replace_permissions(self, actor: Principal, role_id: UUID, codes: list[str]):
        async with self.administration(actor, "access.roles.manage"):
            role = await self._role(role_id)
            self._editable(role)
            permissions = (
                await self.db.scalars(select(Permission).where(Permission.code.in_(codes)))
            ).all()
            if set(codes) - PERMISSIONS.keys() or {p.code for p in permissions} != set(codes):
                raise access_error(
                    "ACCESS_PERMISSION_NOT_FOUND", "One or more permission codes are unknown.", 400
                )
            await self.db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
            self.db.add_all(
                [RolePermission(role_id=role_id, permission_id=p.id) for p in permissions]
            )
            await self.db.flush()
            await self.audit.record_event(
                EventCode.ROLE_PERMISSIONS_CHANGED,
                actor_user_id=actor.user.id,
                resource_type="role",
                resource_id=role.id,
                details={"role_code": role.code, "changed_fields": ["permission_codes"]},
            )
            result = await self._detail(role)
        access_event("ROLE_PERMISSIONS_CHANGED", actor.user.id, role_id)
        return result

    async def assignments(self, pagination, user_id=None, role_id=None, status=None):
        query = select(GlobalRoleAssignment)
        if user_id is not None:
            query = query.where(GlobalRoleAssignment.user_account_id == user_id)
        if role_id is not None:
            query = query.where(GlobalRoleAssignment.role_id == role_id)
        if status is not None:
            query = query.where(
                GlobalRoleAssignment.revoked_at.is_(None)
                if status == "active"
                else GlobalRoleAssignment.revoked_at.is_not(None)
            )
        async with self.db.begin():
            return await self.repo.page(
                query.order_by(GlobalRoleAssignment.assigned_at, GlobalRoleAssignment.id),
                pagination,
                AssignmentView,
            )

    async def assign(self, actor: Principal, body: AssignmentCreate):
        async with self.administration(actor, "access.assignments.manage"):
            user = await AuthRepository(self.db).user_by_id(body.user_id, lock=True)
            if user is None:
                raise access_error("ACCESS_ACCOUNT_NOT_FOUND", "Account not found.", 404)
            role = await self.repo.role_by_code(body.role_code)
            if role is None:
                raise access_error("ACCESS_ROLE_NOT_FOUND", "Role not found.", 404)
            if not role.is_active:
                raise access_error("ACCESS_ROLE_INACTIVE", "Role is inactive.")
            if role.scope_mode != "global":
                raise access_error(
                    "ACCESS_ROLE_SCOPE_INVALID", "Only global roles can receive global assignments."
                )
            if await self.repo.active_assignment(user.id, role.id):
                raise access_error(
                    "ACCESS_ASSIGNMENT_EXISTS", "An active assignment already exists."
                )
            assignment = GlobalRoleAssignment(
                user_account_id=user.id, role_id=role.id, assigned_by_user_id=actor.user.id
            )
            self.db.add(assignment)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.GLOBAL_ROLE_ASSIGNED,
                actor_user_id=actor.user.id,
                resource_type="global_role_assignment",
                resource_id=assignment.id,
                details={"role_code": role.code, "target_user_id": str(assignment.user_account_id)},
            )
            result = AssignmentView.model_validate(assignment)
        access_event("GLOBAL_ROLE_ASSIGNED", actor.user.id, assignment.id)
        return result

    async def revoke(self, actor: Principal, assignment_id: UUID, reason: str):
        async with self.administration(actor, "access.assignments.manage"):
            assignment = await self.db.get(GlobalRoleAssignment, assignment_id)
            if assignment is None:
                raise access_error("ACCESS_ASSIGNMENT_NOT_FOUND", "Assignment not found.", 404)
            if assignment.revoked_at is not None:
                raise access_error("ACCESS_ASSIGNMENT_REVOKED", "Assignment is already revoked.")
            role = await self._role(assignment.role_id)
            if role.code == SYSTEM_ADMINISTRATOR:
                await self.protect_last_admin(assignment.user_account_id)
            assignment.revoked_at = utc_now()
            assignment.revoked_by_user_id = actor.user.id
            assignment.revocation_reason = reason
            await self.db.flush()
            await self.audit.record_event(
                EventCode.GLOBAL_ROLE_REVOKED,
                actor_user_id=actor.user.id,
                resource_type="global_role_assignment",
                resource_id=assignment.id,
                details={"role_code": role.code, "target_user_id": str(assignment.user_account_id)},
            )
            result = AssignmentView.model_validate(assignment)
        access_event("GLOBAL_ROLE_REVOKED", actor.user.id, assignment_id)
        return result

    async def bootstrap(self, email: str, profile):
        """Console-only first administrator; does not modify authentication credentials."""
        from cmam_dhrs.modules.staff.models import StaffProfile

        email = normalize_email(email)
        async with self.db.begin():
            await self.repo.administration_lock()
            if await self.repo.active_admin_ids():
                raise access_error(
                    "ACCESS_BOOTSTRAP_UNAVAILABLE",
                    "An active system administrator already exists. Use the authorized APIs.",
                )
            user = await AuthRepository(self.db).user_by_email(email, lock=True)
            if user is None or user.status != AccountStatus.ACTIVE:
                raise access_error(
                    "ACCESS_BOOTSTRAP_ACCOUNT_INVALID",
                    "Bootstrap requires an existing active account.",
                )
            role = await self.repo.role_by_code(SYSTEM_ADMINISTRATOR)
            if (
                role is None
                or not role.is_active
                or set(await self.repo.role_permissions(role.id)) != set(PERMISSIONS)
            ):
                raise access_error(
                    "ACCESS_BOOTSTRAP_SEED_INVALID",
                    "Apply and verify required access migrations first.",
                )
            if await self.repo.active_assignment(user.id, role.id):
                raise access_error(
                    "ACCESS_ASSIGNMENT_EXISTS", "An active assignment already exists."
                )
            staff = await self.db.scalar(
                select(StaffProfile).where(StaffProfile.user_account_id == user.id)
            )
            created_staff = staff is None
            if staff is None:
                if profile.staff_identifier and await self.db.scalar(
                    select(StaffProfile.id).where(
                        StaffProfile.staff_identifier == profile.staff_identifier
                    )
                ):
                    raise access_error(
                        "STAFF_IDENTIFIER_EXISTS", "Staff identifier already exists."
                    )
                staff = StaffProfile(user_account_id=user.id, **profile.model_dump())
                self.db.add(staff)
            assignment = GlobalRoleAssignment(
                user_account_id=user.id, role_id=role.id, assigned_by_user_id=None
            )
            self.db.add(assignment)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.GLOBAL_ROLE_ASSIGNED,
                actor_user_id=None,
                resource_type="global_role_assignment",
                resource_id=assignment.id,
                details={"role_code": role.code, "target_user_id": str(user.id)},
                context=AuditContext(Source.SCRIPT),
            )
            await self.audit.record_event(
                EventCode.SYSTEM_ADMIN_BOOTSTRAPPED,
                actor_user_id=None,
                resource_type="global_role_assignment",
                resource_id=assignment.id,
                details={"target_user_id": str(user.id)},
                context=AuditContext(Source.SCRIPT),
            )
            if created_staff:
                await self.audit.record_event(
                    EventCode.STAFF_CREATED,
                    actor_user_id=None,
                    resource_type="staff",
                    resource_id=staff.id,
                    details={},
                    context=AuditContext(Source.SCRIPT),
                )
            result = AssignmentView.model_validate(assignment)
        access_event("GLOBAL_ROLE_ASSIGNED", user.id, assignment.id)
        return result
