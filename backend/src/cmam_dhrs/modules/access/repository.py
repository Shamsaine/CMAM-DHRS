from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.modules.access.models import GlobalRoleAssignment, Permission, Role, RolePermission
from cmam_dhrs.modules.access.permissions import SYSTEM_ADMINISTRATOR
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount
from cmam_dhrs.shared.pagination import Page, PaginationParams


class AccessRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def administration_lock(self):
        # Transaction-scoped, shared by every administrative mutation and CLI bootstrap.
        # Acquire before any account/session/role row lock. READ COMMITTED sees the prior commit.
        await self.db.execute(text("SELECT pg_advisory_xact_lock(20760302)"))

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

    async def effective_permissions(self, user_id: UUID) -> list[str]:
        roles = self.effective_roles_query(user_id).with_only_columns(Role.id)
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
