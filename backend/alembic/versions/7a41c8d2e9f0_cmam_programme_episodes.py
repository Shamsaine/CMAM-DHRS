"""CMAM programme components, episodes and component enrollments.

Revision ID: 7a41c8d2e9f0
Revises: 6f04c13a9e28
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "7a41c8d2e9f0"
down_revision: str | Sequence[str] | None = "6f04c13a9e28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen by this migration; structural seeds reflect the supplied training material only.
# PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION.
COMPONENTS = (
    (
        "supplementary_feeding",
        "Supplementary Feeding",
        "Structural component for MAM management. PROVISIONAL — PENDING STAKEHOLDER / "
        "CURRENT NATIONAL PROGRAMME VALIDATION.",
    ),
    (
        "outpatient_care",
        "Outpatient Care",
        "Structural component for SAM care without medical complications. PROVISIONAL — PENDING "
        "STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION.",
    ),
    (
        "inpatient_care",
        "Inpatient Care",
        "Structural component for SAM care with medical complications. PROVISIONAL — PENDING "
        "STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION.",
    ),
)
COMPONENT_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:programme-component:" + code) for code, _, _ in COMPONENTS
}


def seed_components(connection):
    """Insert only the deterministic structural seeds; never appropriate a code collision."""
    for code, name, description in COMPONENTS:
        identifier = COMPONENT_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system, is_active "
                    "FROM programme_components WHERE code = :code OR id = CAST(:id AS UUID)"
                ),
                {"code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        expected = {
            "id": identifier,
            "code": code,
            "name": name,
            "description": description,
            "is_system": True,
            "is_active": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected):
            raise RuntimeError("A seeded CMAM programme component conflicts with existing data.")
        connection.execute(
            sa.text(
                "INSERT INTO programme_components "
                "(id, code, name, description, is_system, is_active) "
                "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name, "description": description},
        )


def upgrade() -> None:
    # Keep programme audit rows in a domain-specific category.
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    op.create_check_constraint(
        "category_valid",
        "audit_events",
        "category IN ('authentication','staff','access','location','reference_data','system',"
        "'cmam')",
    )

    op.create_table(
        "programme_components",
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
        sa.CheckConstraint("code ~ '^[a-z][a-z0-9_]{0,99}$'", name="code_valid"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="name_nonblank"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_programme_components")),
        sa.UniqueConstraint("code", name=op.f("uq_programme_components_code")),
    )
    op.create_index(
        "ix_programme_components_active_code", "programme_components", ["is_active", "code"]
    )
    op.create_table(
        "cmam_episodes",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("opened_on", sa.Date(), nullable=False),
        sa.Column("opened_location_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("closed_by_user_id", sa.Uuid(), nullable=True),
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
            "(closed_on IS NULL) = (closed_by_user_id IS NULL)", name="close_actor_consistent"
        ),
        sa.CheckConstraint(
            "closed_on IS NULL OR closed_on >= opened_on", name="closed_date_ordered"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_cmam_episodes_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["opened_location_id"],
            ["locations.id"],
            name=op.f("fk_cmam_episodes_opened_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["opened_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_cmam_episodes_opened_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_cmam_episodes_closed_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cmam_episodes")),
    )
    op.create_index(
        "uq_cmam_episodes_patient_open",
        "cmam_episodes",
        ["patient_id"],
        unique=True,
        postgresql_where=sa.text("closed_on IS NULL"),
    )
    op.create_index(
        "ix_cmam_episodes_patient_opened", "cmam_episodes", ["patient_id", "opened_on", "id"]
    )
    op.create_index(
        "ix_cmam_episodes_location_opened", "cmam_episodes", ["opened_location_id", "opened_on"]
    )
    op.create_table(
        "component_enrollments",
        sa.Column("episode_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("service_location_id", sa.Uuid(), nullable=False),
        sa.Column("enrolled_on", sa.Date(), nullable=False),
        sa.Column("enrolled_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("ended_by_user_id", sa.Uuid(), nullable=True),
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
            "(ended_on IS NULL) = (ended_by_user_id IS NULL)", name="end_actor_consistent"
        ),
        sa.CheckConstraint("ended_on IS NULL OR ended_on >= enrolled_on", name="end_date_ordered"),
        sa.ForeignKeyConstraint(
            ["episode_id"],
            ["cmam_episodes.id"],
            name=op.f("fk_component_enrollments_episode_id_cmam_episodes"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["component_id"],
            ["programme_components.id"],
            name=op.f("fk_component_enrollments_component_id_programme_components"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["service_location_id"],
            ["locations.id"],
            name=op.f("fk_component_enrollments_service_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["enrolled_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_component_enrollments_enrolled_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ended_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_component_enrollments_ended_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_component_enrollments")),
    )
    op.create_index(
        "uq_component_enrollments_episode_component_active",
        "component_enrollments",
        ["episode_id", "component_id"],
        unique=True,
        postgresql_where=sa.text("ended_on IS NULL"),
    )
    op.create_index(
        "ix_component_enrollments_episode_history",
        "component_enrollments",
        ["episode_id", "enrolled_on", "id"],
    )
    op.create_index(
        "ix_component_enrollments_component_active",
        "component_enrollments",
        ["component_id", "ended_on"],
    )
    op.create_index(
        "ix_component_enrollments_location_active",
        "component_enrollments",
        ["service_location_id", "ended_on"],
    )
    seed_components(op.get_bind())


def downgrade() -> None:
    op.drop_index("ix_component_enrollments_location_active", table_name="component_enrollments")
    op.drop_index("ix_component_enrollments_component_active", table_name="component_enrollments")
    op.drop_index("ix_component_enrollments_episode_history", table_name="component_enrollments")
    op.drop_index(
        "uq_component_enrollments_episode_component_active",
        table_name="component_enrollments",
        postgresql_where=sa.text("ended_on IS NULL"),
    )
    op.drop_table("component_enrollments")
    op.drop_index("ix_cmam_episodes_location_opened", table_name="cmam_episodes")
    op.drop_index("ix_cmam_episodes_patient_opened", table_name="cmam_episodes")
    op.drop_index(
        "uq_cmam_episodes_patient_open",
        table_name="cmam_episodes",
        postgresql_where=sa.text("closed_on IS NULL"),
    )
    op.drop_table("cmam_episodes")
    op.drop_index("ix_programme_components_active_code", table_name="programme_components")
    for identifier in COMPONENT_IDS.values():
        op.execute(
            sa.text("DELETE FROM programme_components WHERE id = CAST(:id AS UUID)").bindparams(
                id=str(identifier)
            )
        )
    op.drop_table("programme_components")

    bind = op.get_bind()
    has_history = bind.execute(
        sa.text("SELECT 1 FROM audit_events WHERE category = 'cmam' LIMIT 1")
    ).scalar()
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    allowed = "'authentication','staff','access','location','reference_data','system'"
    if has_history:
        # Immutable audit rows survive downgrade, so retain their valid category as well.
        allowed += ",'cmam'"
    op.create_check_constraint("category_valid", "audit_events", f"category IN ({allowed})")
