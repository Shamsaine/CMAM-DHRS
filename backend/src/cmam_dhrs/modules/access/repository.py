from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.modules.access.models import (
    GlobalRoleAssignment,
    LocationRoleAssignment,
    Permission,
    Role,
    RolePermission,
)
from cmam_dhrs.modules.access.permissions import SYSTEM_ADMINISTRATOR
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.locations.repository import ancestors, descendants
from cmam_dhrs.shared.pagination import Page, PaginationParams


class AccessRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def administration_lock(self, *, shared=False):
        # Transaction-scoped, shared by every administrative mutation and CLI bootstrap.
        # Acquire before any account/session/role row lock. READ COMMITTED sees the prior commit.
        function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
        await self.db.execute(text(f"SELECT {function}(20760302)"))

    def effective_roles_query(self, user_id: UUID):
        return (
            select(Role)
            .join(GlobalRoleAssignment, GlobalRoleAssignment.role_id == Role.id)
            .join(UserAccount, UserAccount.id == GlobalRoleAssignment.user_account_id)
            .where(
                UserAccount.id == user_id,
                UserAccount.status == AccountStatus.ACTIVE,
                GlobalRoleAssignment.revoked_at.is_(None),
                Role.is_active.is_(True),
                Role.scope_mode == "global",
            )
        )

    async def effective_roles(self, user_id: UUID):
        return (
            await self.db.scalars(self.effective_roles_query(user_id).order_by(Role.code))
        ).all()

    def scoped_assignments_query(self, user_id: UUID):
        return (
            select(LocationRoleAssignment)
            .join(Role, Role.id == LocationRoleAssignment.role_id)
            .join(UserAccount, UserAccount.id == LocationRoleAssignment.user_account_id)
            .where(
                UserAccount.id == user_id,
                UserAccount.status == AccountStatus.ACTIVE,
                LocationRoleAssignment.revoked_at.is_(None),
                Role.is_active.is_(True),
                Role.scope_mode == "location",
            )
        )

    def scope_roots(self, user_id: UUID, code: str):
        return (
            self.scoped_assignments_query(user_id)
            .join(RolePermission, RolePermission.role_id == Role.id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(Permission.code == code)
            .with_only_columns(LocationRoleAssignment.location_id)
        )

    def visible_locations(self, user_id: UUID, code: str):
        return descendants(self.scope_roots(user_id, code))

    async def effective_scopes(self, user_id: UUID):
        from cmam_dhrs.modules.access.schemas import EffectiveRole, LocationScope
        from cmam_dhrs.modules.locations.schemas import LocationSummary

        rows = (
            await self.db.execute(
                self.scoped_assignments_query(user_id)
                .join(Location, Location.id == LocationRoleAssignment.location_id)
                .with_only_columns(LocationRoleAssignment.id, Location, Role)
                .order_by(Location.id, Role.code, LocationRoleAssignment.id)
            )
        ).all()
        return [
            LocationScope(
                assignment_id=identifier,
                location=LocationSummary.model_validate(location),
                role=EffectiveRole.model_validate(role),
                permissions=await self.role_permissions(role.id),
            )
            for identifier, location, role in rows
        ]

    async def effective_permissions(
        self, user_id: UUID, location_id: UUID | None = None
    ) -> list[str]:
        roles = self.effective_roles_query(user_id).with_only_columns(Role.id)
        if location_id is not None:
            chain = ancestors(location_id)
            scoped = (
                self.scoped_assignments_query(user_id)
                .where(LocationRoleAssignment.location_id.in_(select(chain.c.id)))
                .with_only_columns(Role.id)
            )
            roles = roles.union(scoped)
        return list(
            await self.db.scalars(
                select(Permission.code)
                .join(RolePermission)
                .where(RolePermission.role_id.in_(roles))
                .distinct()
                .order_by(Permission.code)
            )
        )

    async def active_admin_ids(self) -> set[UUID]:
        return set(
            await self.db.scalars(
                select(GlobalRoleAssignment.user_account_id)
                .join(Role, Role.id == GlobalRoleAssignment.role_id)
                .join(UserAccount, UserAccount.id == GlobalRoleAssignment.user_account_id)
                .where(
                    Role.code == SYSTEM_ADMINISTRATOR,
                    Role.is_active.is_(True),
                    Role.scope_mode == "global",
                    GlobalRoleAssignment.revoked_at.is_(None),
                    UserAccount.status == AccountStatus.ACTIVE,
                )
            )
        )

    async def role(self, identifier: UUID) -> Role | None:
        return await self.db.get(Role, identifier, populate_existing=True)

    async def role_by_code(self, code: str) -> Role | None:
        return await self.db.scalar(select(Role).where(Role.code == code))

    async def role_permissions(self, role_id: UUID) -> list[str]:
        return list(
            await self.db.scalars(
                select(Permission.code)
                .join(RolePermission)
                .where(RolePermission.role_id == role_id)
                .order_by(Permission.code)
            )
        )

    async def has_assignment_history(self, role_id: UUID) -> bool:
        if await self.db.scalar(
            select(LocationRoleAssignment.id)
            .where(LocationRoleAssignment.role_id == role_id)
            .limit(1)
        ):
            return True
        return bool(
            await self.db.scalar(
                select(GlobalRoleAssignment.id)
                .where(GlobalRoleAssignment.role_id == role_id)
                .limit(1)
            )
        )

    async def active_assignment(self, user_id: UUID, role_id: UUID):
        return await self.db.scalar(
            select(GlobalRoleAssignment).where(
                GlobalRoleAssignment.user_account_id == user_id,
                GlobalRoleAssignment.role_id == role_id,
                GlobalRoleAssignment.revoked_at.is_(None),
            )
        )

    async def page(self, query, pagination: PaginationParams, view):
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = (
            await self.db.scalars(query.offset(pagination.offset).limit(pagination.page_size))
        ).all()
        return Page[view](
            items=[view.model_validate(row) for row in rows], total=total, **pagination.model_dump()
        )
