"""immutable_audit_reference_data

Revision ID: 5e93b02f8d17
Revises: 4d82a91e7c06
Create Date: 2026-10-18 21:49:46.101412
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "5e93b02f8d17"
down_revision: str | Sequence[str] | None = "4d82a91e7c06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Frozen Stage 5 permissions. No reference sets or values are seeded.
PERMISSIONS = {"audit.read": "Read audit events", "reference_data.manage": "Manage reference data"}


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
    # Reviewed: three new tables only; preserve all earlier domain data.
    op.create_table(
        "reference_sets",
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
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
            "code ~ '^[a-z][a-z0-9_]{0,99}$'", name=op.f("ck_reference_sets_code_valid")
        ),
        sa.CheckConstraint("length(btrim(name)) > 0", name=op.f("ck_reference_sets_name_nonblank")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reference_sets")),
        sa.UniqueConstraint("code", name=op.f("uq_reference_sets_code")),
    )
    op.create_index(
        "ix_reference_sets_active_code", "reference_sets", ["is_active", "code"], unique=False
    )
    op.create_table(
        "audit_events",
        sa.Column("event_code", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=16), server_default="success", nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("resource_type", sa.String(length=100), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "category IN ('authentication','staff','access','location','reference_data','system')",
            name=op.f("ck_audit_events_category_valid"),
        ),
        sa.CheckConstraint(
            "event_code ~ '^[A-Z][A-Z0-9_]*[.][A-Z][A-Z0-9_]*$'",
            name=op.f("ck_audit_events_event_code_valid"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(details) = 'object'", name=op.f("ck_audit_events_details_object")
        ),
        sa.CheckConstraint(
            "outcome IN ('success','failure','denied')", name=op.f("ck_audit_events_outcome_valid")
        ),
        sa.CheckConstraint(
            "source IN ('api','script','worker','system')",
            name=op.f("ck_audit_events_source_valid"),
        ),
        sa.CheckConstraint(
            "(resource_type IS NULL) = (resource_id IS NULL)",
            name=op.f("ck_audit_events_resource_pair"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_audit_events_actor_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_audit_events_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index(
        "ix_audit_events_actor_time", "audit_events", ["actor_user_id", "occurred_at"], unique=False
    )
    op.create_index(
        "ix_audit_events_category_time", "audit_events", ["category", "occurred_at"], unique=False
    )
    op.create_index(
        "ix_audit_events_event_time", "audit_events", ["event_code", "occurred_at"], unique=False
    )
    op.create_index(
        "ix_audit_events_location_time",
        "audit_events",
        ["location_id", "occurred_at"],
        unique=False,
    )
    op.create_index("ix_audit_events_request", "audit_events", ["request_id"], unique=False)
    op.create_index(
        "ix_audit_events_resource", "audit_events", ["resource_type", "resource_id"], unique=False
    )
    op.create_index("ix_audit_events_time", "audit_events", ["occurred_at", "id"], unique=False)
    op.create_table(
        "reference_values",
        sa.Column("reference_set_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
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
            "code ~ '^[a-z][a-z0-9_]{0,99}$'", name=op.f("ck_reference_values_code_valid")
        ),
        sa.CheckConstraint(
            "length(btrim(label)) > 0", name=op.f("ck_reference_values_label_nonblank")
        ),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_reference_values_sort_order_valid")),
        sa.CheckConstraint(
            "valid_from IS NULL OR valid_to IS NULL OR valid_to >= valid_from",
            name=op.f("ck_reference_values_dates_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["reference_set_id"],
            ["reference_sets.id"],
            name=op.f("fk_reference_values_reference_set_id_reference_sets"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reference_values")),
        sa.UniqueConstraint(
            "reference_set_id", "code", name=op.f("uq_reference_values_reference_set_id")
        ),
    )
    op.create_index(
        "ix_reference_values_set_active_order",
        "reference_values",
        ["reference_set_id", "is_active", "sort_order"],
        unique=False,
    )
    # Statement trigger also rejects zero-row writes and TRUNCATE.
    op.execute("""
        CREATE FUNCTION reject_audit_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only' USING ERRCODE = '55000';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER audit_events_immutable
        BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_mutation()
    """)
    seed_required_data(op.get_bind())


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_events_immutable ON audit_events")
    op.execute("DROP FUNCTION reject_audit_mutation()")
    op.drop_index("ix_reference_values_set_active_order", table_name="reference_values")
    op.drop_table("reference_values")
    op.drop_index("ix_audit_events_time", table_name="audit_events")
    op.drop_index("ix_audit_events_resource", table_name="audit_events")
    op.drop_index("ix_audit_events_request", table_name="audit_events")
    op.drop_index("ix_audit_events_location_time", table_name="audit_events")
    op.drop_index("ix_audit_events_event_time", table_name="audit_events")
    op.drop_index("ix_audit_events_category_time", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_time", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_reference_sets_active_code", table_name="reference_sets")
    op.drop_table("reference_sets")
    for code in PERMISSIONS:
        op.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ).bindparams(code=code)
        )
        op.execute(sa.text("DELETE FROM permissions WHERE code = :code").bindparams(code=code))
