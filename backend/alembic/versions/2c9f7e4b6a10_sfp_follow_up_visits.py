"""Add historical SFP follow-up visits and permissions.

Revision ID: 2c9f7e4b6a10
Revises: 8b2d7f4a1c60
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "2c9f7e4b6a10"
down_revision: str | Sequence[str] | None = "8b2d7f4a1c60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = {
    "sfp.visits.read": "Read SFP follow-up visits",
    "sfp.visits.create": "Create SFP follow-up visits",
    "sfp.visits.correct": "Correct SFP follow-up visits",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}


def seed_permissions(connection):
    for code, name in PERMISSIONS.items():
        identifier = PERMISSION_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system FROM permissions "
                    "WHERE code = :code OR id = CAST(:id AS UUID)"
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
            "description": name,
            "is_system": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected):
            raise RuntimeError("A controlled SFP visit permission conflicts with existing data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        connection.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
                "WHERE r.code = 'system_administrator' AND p.code = :code "
                "ON CONFLICT DO NOTHING"
            ),
            {"code": code},
        )


def upgrade() -> None:
    op.create_table(
        "sfp_follow_up_visits",
        sa.Column("sfp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("height_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("muac_mm", sa.Integer(), nullable=True),
        sa.Column("wfh_value", sa.Numeric(7, 3), nullable=True),
        sa.Column("wfh_reference_standard", sa.String(32), nullable=True),
        sa.Column("remarks", sa.String(2000), nullable=True),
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
            "weight_kg IS NULL OR (weight_kg >= 0 AND weight_kg != 'NaN'::numeric "
            "AND weight_kg < 'Infinity'::numeric)",
            name=op.f("ck_sfp_follow_up_visits_weight_valid"),
        ),
        sa.CheckConstraint(
            "height_cm IS NULL OR (height_cm >= 0 AND height_cm != 'NaN'::numeric "
            "AND height_cm < 'Infinity'::numeric)",
            name=op.f("ck_sfp_follow_up_visits_height_valid"),
        ),
        sa.CheckConstraint(
            "muac_mm IS NULL OR muac_mm >= 0",
            name=op.f("ck_sfp_follow_up_visits_muac_nonnegative"),
        ),
        sa.CheckConstraint(
            "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric "
            "AND wfh_value < 'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)",
            name=op.f("ck_sfp_follow_up_visits_wfh_finite"),
        ),
        sa.CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)",
            name=op.f("ck_sfp_follow_up_visits_wfh_standard_consistent"),
        ),
        sa.CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name=op.f("ck_sfp_follow_up_visits_wfh_standard_valid"),
        ),
        sa.CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name=op.f("ck_sfp_follow_up_visits_wfh_nchs_nonnegative"),
        ),
        sa.CheckConstraint(
            "remarks IS NULL OR length(btrim(remarks)) > 0",
            name=op.f("ck_sfp_follow_up_visits_remarks_nonblank"),
        ),
        sa.ForeignKeyConstraint(
            ["sfp_admission_id"],
            ["sfp_admissions.id"],
            name=op.f("fk_sfp_follow_up_visits_sfp_admission_id_sfp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sfp_follow_up_visits")),
    )
    op.create_index(
        "ix_sfp_follow_up_visits_admission_date",
        "sfp_follow_up_visits",
        ["sfp_admission_id", "visit_date", "created_at", "id"],
    )
    seed_permissions(op.get_bind())


def downgrade() -> None:
    connection = op.get_bind()
    count = connection.scalar(sa.text("SELECT count(*) FROM sfp_follow_up_visits"))
    if count:
        raise RuntimeError(
            "Stage 9 downgrade refused: follow-up visit history exists; "
            "preserve or migrate it first."
        )
    op.drop_index("ix_sfp_follow_up_visits_admission_date", table_name="sfp_follow_up_visits")
    op.drop_table("sfp_follow_up_visits")
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"),
            {"id": identifier},
        )
        connection.execute(
            sa.text("DELETE FROM permissions WHERE id = :id"),
            {"id": identifier},
        )
