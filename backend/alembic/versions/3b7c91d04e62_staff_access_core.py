"""staff_access_core

Revision ID: 3b7c91d04e62
Revises: 1555d647dee8
Create Date: 2026-10-16 21:20:35.141868
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "3b7c91d04e62"
down_revision: str | Sequence[str] | None = "1555d647dee8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def seed_required_data(connection):
    # Frozen Stage 3 snapshot: historical migrations must not import mutable app catalogues.
    permissions = {
        "staff.read": "Read staff",
        "staff.create": "Create staff",
        "staff.update": "Update staff profiles",
        "staff.deactivate": "Disable and reactivate staff accounts",
        "access.permissions.read": "Read permission catalogue",
        "access.roles.read": "Read role catalogue",
        "access.roles.manage": "Manage roles and their permissions",
        "access.assignments.read": "Read global role assignments",
        "access.assignments.manage": "Assign and revoke global roles",
    }
    connection.execute(
        sa.text(
            "INSERT INTO roles (id, code, name, description, scope_mode, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), 'system_administrator', 'System Administrator', "
            "'Technical system administration', 'global', true, true) ON CONFLICT (code) DO NOTHING"
        ),
        {"id": str(uuid5(NAMESPACE_URL, "cmam-dhrs:role:system_administrator"))},
    )
    for code, name in permissions.items():
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {
                "id": str(uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code)),
                "code": code,
                "name": name,
            },
        )
        connection.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
                "WHERE r.code = 'system_administrator' AND p.code = :code ON CONFLICT DO NOTHING"
            ),
            {"code": code},
        )


def upgrade() -> None:
    # Reviewed: five new tables only; Stage 2 authentication tables remain unchanged.
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "roles",
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("scope_mode", sa.String(length=16), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "code != 'system_administrator' OR (is_system AND is_active AND scope_mode = 'global')",
            name=op.f("ck_roles_system_admin_valid"),
        ),
        sa.CheckConstraint(
            "scope_mode IN ('global', 'location')", name=op.f("ck_roles_scope_mode_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("code", name=op.f("uq_roles_code")),
        sa.UniqueConstraint("id", "scope_mode", name=op.f("uq_roles_id")),
    )
    op.create_table(
        "global_role_assignments",
        sa.Column("user_account_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("role_scope", sa.String(length=16), server_default="global", nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assigned_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revocation_reason", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "role_scope = 'global'", name=op.f("ck_global_role_assignments_global_only")
        ),
        sa.CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason IS NULL) "
            "OR (revoked_at IS NOT NULL AND revocation_reason IS NOT NULL)",
            name=op.f("ck_global_role_assignments_revocation_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_global_role_assignments_assigned_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_global_role_assignments_revoked_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id", "role_scope"],
            ["roles.id", "roles.scope_mode"],
            name=op.f("fk_global_role_assignments_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_account_id"],
            ["user_accounts.id"],
            name=op.f("fk_global_role_assignments_user_account_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_global_role_assignments")),
    )
    op.create_index(
        "ix_global_role_assignments_role_revoked",
        "global_role_assignments",
        ["role_id", "revoked_at"],
        unique=False,
    )
    op.create_index(
        "ix_global_role_assignments_user_history",
        "global_role_assignments",
        ["user_account_id", "assigned_at"],
        unique=False,
    )
    op.create_index(
        "uq_global_role_assignments_active",
        "global_role_assignments",
        ["user_account_id", "role_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_permissions_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name=op.f("pk_role_permissions")),
    )
    op.create_index(
        op.f("ix_role_permissions_permission_id"),
        "role_permissions",
        ["permission_id"],
        unique=False,
    )
    op.create_table(
        "staff_profiles",
        sa.Column("user_account_id", sa.Uuid(), nullable=False),
        sa.Column("first_name", sa.String(length=100), nullable=False),
        sa.Column("middle_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=False),
        sa.Column("phone_number", sa.String(length=40), nullable=True),
        sa.Column("staff_identifier", sa.String(length=100), nullable=True),
        sa.Column("job_title", sa.String(length=200), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(btrim(first_name)) > 0", name=op.f("ck_staff_profiles_first_name_not_blank")
        ),
        sa.CheckConstraint(
            "length(btrim(last_name)) > 0", name=op.f("ck_staff_profiles_last_name_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["user_account_id"],
            ["user_accounts.id"],
            name=op.f("fk_staff_profiles_user_account_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_staff_profiles")),
        sa.UniqueConstraint("staff_identifier", name=op.f("uq_staff_profiles_staff_identifier")),
        sa.UniqueConstraint("user_account_id", name=op.f("uq_staff_profiles_user_account_id")),
    )
    seed_required_data(op.get_bind())


def downgrade() -> None:
    # Drops Stage 3 data with its schema; preserves all Stage 2 accounts and authentication data.
    op.drop_table("staff_profiles")
    op.drop_index(op.f("ix_role_permissions_permission_id"), table_name="role_permissions")
    op.drop_table("role_permissions")
    op.drop_index(
        "uq_global_role_assignments_active",
        table_name="global_role_assignments",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_index("ix_global_role_assignments_user_history", table_name="global_role_assignments")
    op.drop_index("ix_global_role_assignments_role_revoked", table_name="global_role_assignments")
    op.drop_table("global_role_assignments")
    op.drop_table("roles")
    op.drop_table("permissions")
