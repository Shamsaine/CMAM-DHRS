"""location_hierarchy_scoped_access

Revision ID: 4d82a91e7c06
Revises: 3b7c91d04e62
Create Date: 2026-10-17 14:12:20.263885
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "4d82a91e7c06"
down_revision: str | Sequence[str] | None = "3b7c91d04e62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Frozen Stage 4 catalogue; no geographic or programme data is seeded.
PERMISSIONS = {
    "locations.read": "Read locations",
    "locations.manage": "Manage locations",
    "access.location_assignments.read": "Read location role assignments",
    "access.location_assignments.manage": "Assign and revoke location roles",
}


def seed_required_data(connection):
    for code, name in PERMISSIONS.items():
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
    # Reviewed: Stage 4 tables only; preserve all prior-stage tables.
    op.create_table(
        "locations",
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
            "(type = 'state') = (parent_id IS NULL)", name=op.f("ck_locations_root_valid")
        ),
        sa.CheckConstraint(
            "type IN ('state','lga','ward','community','facility')",
            name=op.f("ck_locations_type_valid"),
        ),
        sa.CheckConstraint(
            "code IS NULL OR (length(code) > 0 AND code = upper(btrim(code)))",
            name=op.f("ck_locations_code_normalized"),
        ),
        sa.CheckConstraint("length(btrim(name)) > 0", name=op.f("ck_locations_name_nonblank")),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id != id", name=op.f("ck_locations_not_self_parent")
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["locations.id"],
            name=op.f("fk_locations_parent_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_locations")),
        sa.UniqueConstraint("type", "code", name=op.f("uq_locations_type")),
    )
    op.create_index(
        "ix_locations_parent_type_active",
        "locations",
        ["parent_id", "type", "is_active"],
        unique=False,
    )
    op.create_index("ix_locations_type_active", "locations", ["type", "is_active"], unique=False)
    op.create_index(
        "uq_locations_root_name",
        "locations",
        ["type", sa.literal_column("lower(btrim(name))")],
        unique=True,
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    op.create_index(
        "uq_locations_sibling_name",
        "locations",
        ["parent_id", "type", sa.literal_column("lower(btrim(name))")],
        unique=True,
        postgresql_where=sa.text("parent_id IS NOT NULL"),
    )
    op.create_table(
        "location_role_assignments",
        sa.Column("user_account_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("role_scope", sa.String(length=16), server_default="location", nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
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
            "role_scope = 'location'", name=op.f("ck_location_role_assignments_location_only")
        ),
        sa.CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason IS NULL) "
            "OR (revoked_at IS NOT NULL AND revocation_reason IS NOT NULL)",
            name=op.f("ck_location_role_assignments_revocation_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_location_role_assignments_assigned_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_location_role_assignments_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_location_role_assignments_revoked_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id", "role_scope"],
            ["roles.id", "roles.scope_mode"],
            name=op.f("fk_location_role_assignments_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_account_id"],
            ["user_accounts.id"],
            name=op.f("fk_location_role_assignments_user_account_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_location_role_assignments")),
    )
    op.create_index(
        "ix_location_role_assignments_location_revoked",
        "location_role_assignments",
        ["location_id", "revoked_at"],
        unique=False,
    )
    op.create_index(
        "ix_location_role_assignments_role_revoked",
        "location_role_assignments",
        ["role_id", "revoked_at"],
        unique=False,
    )
    op.create_index(
        "ix_location_role_assignments_user_history",
        "location_role_assignments",
        ["user_account_id", "assigned_at"],
        unique=False,
    )
    op.create_index(
        "uq_location_role_assignments_active",
        "location_role_assignments",
        ["user_account_id", "role_id", "location_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    seed_required_data(op.get_bind())


def downgrade() -> None:
    # Reviewed: Stage 4 tables only; preserve all prior-stage tables.
    op.drop_index(
        "uq_location_role_assignments_active",
        table_name="location_role_assignments",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_index(
        "ix_location_role_assignments_user_history", table_name="location_role_assignments"
    )
    op.drop_index(
        "ix_location_role_assignments_role_revoked", table_name="location_role_assignments"
    )
    op.drop_index(
        "ix_location_role_assignments_location_revoked", table_name="location_role_assignments"
    )
    op.drop_table("location_role_assignments")
    op.drop_index(
        "uq_locations_sibling_name",
        table_name="locations",
        postgresql_where=sa.text("parent_id IS NOT NULL"),
    )
    op.drop_index(
        "uq_locations_root_name",
        table_name="locations",
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    op.drop_index("ix_locations_type_active", table_name="locations")
    op.drop_index("ix_locations_parent_type_active", table_name="locations")
    op.drop_table("locations")
    # Remove only this stage's permission links and catalogue entries.
    for code in PERMISSIONS:
        op.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ).bindparams(code=code)
        )
        op.execute(sa.text("DELETE FROM permissions WHERE code = :code").bindparams(code=code))
