from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Permission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("code"),)

    code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(1000))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)


class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("code"),
        UniqueConstraint("id", "scope_mode"),
        CheckConstraint("scope_mode IN ('global', 'location')", name="scope_mode_valid"),
        CheckConstraint(
            "code != 'system_administrator' OR (is_system AND is_active AND scope_mode = 'global')",
            name="system_admin_valid",
        ),
    )

    code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(1000))
    scope_mode: Mapped[str] = mapped_column(String(16), default="global")
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), primary_key=True
    )
    permission_id: Mapped[UUID] = mapped_column(
        ForeignKey("permissions.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GlobalRoleAssignment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "global_role_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["role_id", "role_scope"], ["roles.id", "roles.scope_mode"], ondelete="RESTRICT"
        ),
        CheckConstraint("role_scope = 'global'", name="global_only"),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason IS NULL) "
            "OR (revoked_at IS NOT NULL AND revocation_reason IS NOT NULL)",
            name="revocation_consistent",
        ),
        Index(
            "uq_global_role_assignments_active",
            "user_account_id",
            "role_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_global_role_assignments_user_history", "user_account_id", "assigned_at"),
        Index("ix_global_role_assignments_role_revoked", "role_id", "revoked_at"),
    )

    user_account_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    role_id: Mapped[UUID] = mapped_column()
    # Constant discriminator enforces a real composite FK; never a polymorphic scope ID.
    role_scope: Mapped[str] = mapped_column(String(16), default="global", server_default="global")
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    revocation_reason: Mapped[str | None] = mapped_column(String(500))


class LocationRoleAssignment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "location_role_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["role_id", "role_scope"], ["roles.id", "roles.scope_mode"], ondelete="RESTRICT"
        ),
        CheckConstraint("role_scope = 'location'", name="location_only"),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason IS NULL) "
            "OR (revoked_at IS NOT NULL AND revocation_reason IS NOT NULL)",
            name="revocation_consistent",
        ),
        Index(
            "uq_location_role_assignments_active",
            "user_account_id",
            "role_id",
            "location_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_location_role_assignments_user_history", "user_account_id", "assigned_at"),
        Index("ix_location_role_assignments_role_revoked", "role_id", "revoked_at"),
        Index("ix_location_role_assignments_location_revoked", "location_id", "revoked_at"),
    )

    user_account_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    role_id: Mapped[UUID] = mapped_column()
    role_scope: Mapped[str] = mapped_column(
        String(16), default="location", server_default="location"
    )
    location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    revocation_reason: Mapped[str | None] = mapped_column(String(500))
