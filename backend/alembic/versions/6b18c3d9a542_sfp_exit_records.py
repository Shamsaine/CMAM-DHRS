"""Record SFP exit fields and close the linked component enrollment.

Revision ID: 6b18c3d9a542
Revises: 4a9e6d1c7b32
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "6b18c3d9a542"
down_revision: str | Sequence[str] | None = "4a9e6d1c7b32"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXIT_SET_CODE = "sfp_exit_category"
EXIT_CATEGORIES = (
    ("cured", "Cured", 10),
    ("died", "Died", 20),
    ("defaulted", "Defaulted", 30),
    ("non_recovered", "Non-recovered", 40),
    ("referral", "Referral", 50),
)
SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + EXIT_SET_CODE)
VALUE_IDS = {
    code: uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{EXIT_SET_CODE}:{code}")
    for code, _, _ in EXIT_CATEGORIES
}
PERMISSIONS = {
    "sfp.exits.read": "Read SFP exit records",
    "sfp.exits.create": "Record SFP exits",
    "sfp.exits.correct": "Correct SFP exit records",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
SOURCE_NOTE = (
    "Provisional recording category transcribed from Handout 6.7; pending current programme "
    "validation. This value is not a clinical rule or eligibility criterion."
)


def seed_exit_categories(connection):
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, code, name, description, is_system FROM reference_sets "
                "WHERE code = :code OR id = CAST(:id AS UUID)"
            ),
            {"code": EXIT_SET_CODE, "id": str(SET_ID)},
        )
        .mappings()
        .all()
    )
    expected_set = {
        "id": SET_ID,
        "code": EXIT_SET_CODE,
        "name": "SFP exit categories",
        "description": "Provisional source-form recording categories pending programme validation.",
        "is_system": True,
    }
    if rows and (len(rows) != 1 or dict(rows[0]) != expected_set):
        raise RuntimeError("The controlled SFP exit reference set conflicts with existing data.")
    connection.execute(
        sa.text(
            "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {key: str(value) if key == "id" else value for key, value in expected_set.items()},
    )
    for code, label, sort_order in EXIT_CATEGORIES:
        identifier = VALUE_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, reference_set_id, code, label, description, sort_order, "
                    "is_active, valid_from, valid_to FROM reference_values "
                    "WHERE (reference_set_id = CAST(:set_id AS UUID) AND code = :code) "
                    "OR id = CAST(:id AS UUID)"
                ),
                {"set_id": str(SET_ID), "code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        expected_value = {
            "id": identifier,
            "reference_set_id": SET_ID,
            "code": code,
            "label": label,
            "description": SOURCE_NOTE,
            "sort_order": sort_order,
            "is_active": True,
            "valid_from": None,
            "valid_to": None,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected_value):
            raise RuntimeError(f"The controlled SFP exit category {code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO reference_values "
                "(id, reference_set_id, code, label, description, sort_order, is_active) "
                "VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, :label, "
                ":description, :sort_order, true) ON CONFLICT (id) DO NOTHING"
            ),
            {
                "id": str(identifier),
                "set_id": str(SET_ID),
                "code": code,
                "label": label,
                "description": SOURCE_NOTE,
                "sort_order": sort_order,
            },
        )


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
            raise RuntimeError(f"The controlled SFP permission {code!r} conflicts with data.")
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
        "sfp_exit_records",
        sa.Column("sfp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("exit_category_reference_id", sa.Uuid(), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=False),
        sa.Column("discharge_weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("discharge_height_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("discharge_muac_mm", sa.Integer(), nullable=True),
        sa.Column("discharge_wfh_value", sa.Numeric(7, 3), nullable=True),
        sa.Column("discharge_wfh_reference_standard", sa.String(32), nullable=True),
        sa.Column("length_of_stay_days", sa.Integer(), nullable=True),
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
            "discharge_weight_kg IS NULL OR (discharge_weight_kg >= 0 "
            "AND discharge_weight_kg != 'NaN'::numeric "
            "AND discharge_weight_kg < 'Infinity'::numeric)",
            name=op.f("ck_sfp_exit_records_weight_valid"),
        ),
        sa.CheckConstraint(
            "discharge_height_cm IS NULL OR (discharge_height_cm >= 0 "
            "AND discharge_height_cm != 'NaN'::numeric "
            "AND discharge_height_cm < 'Infinity'::numeric)",
            name=op.f("ck_sfp_exit_records_height_valid"),
        ),
        sa.CheckConstraint(
            "discharge_muac_mm IS NULL OR discharge_muac_mm >= 0",
            name=op.f("ck_sfp_exit_records_muac_nonnegative"),
        ),
        sa.CheckConstraint(
            "discharge_wfh_value IS NULL OR (discharge_wfh_value != 'NaN'::numeric "
            "AND discharge_wfh_value < 'Infinity'::numeric "
            "AND discharge_wfh_value > '-Infinity'::numeric)",
            name=op.f("ck_sfp_exit_records_wfh_finite"),
        ),
        sa.CheckConstraint(
            "(discharge_wfh_value IS NULL) = (discharge_wfh_reference_standard IS NULL)",
            name=op.f("ck_sfp_exit_records_wfh_standard_consistent"),
        ),
        sa.CheckConstraint(
            "discharge_wfh_reference_standard IS NULL OR discharge_wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name=op.f("ck_sfp_exit_records_wfh_standard_valid"),
        ),
        sa.CheckConstraint(
            "discharge_wfh_reference_standard IS NULL OR "
            "discharge_wfh_reference_standard != 'nchs_percent_median' "
            "OR discharge_wfh_value >= 0",
            name=op.f("ck_sfp_exit_records_wfh_nchs_nonnegative"),
        ),
        sa.CheckConstraint(
            "length_of_stay_days IS NULL OR length_of_stay_days >= 0",
            name=op.f("ck_sfp_exit_records_length_of_stay_nonnegative"),
        ),
        sa.ForeignKeyConstraint(
            ["sfp_admission_id"],
            ["sfp_admissions.id"],
            name=op.f("fk_sfp_exit_records_sfp_admission_id_sfp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["exit_category_reference_id"],
            ["reference_values.id"],
            name=op.f("fk_sfp_exit_records_exit_category_reference_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sfp_exit_records")),
        sa.UniqueConstraint("sfp_admission_id", name=op.f("uq_sfp_exit_records_sfp_admission_id")),
    )
    op.create_index(
        "ix_sfp_exit_records_category", "sfp_exit_records", ["exit_category_reference_id"]
    )
    op.create_index(
        "ix_sfp_exit_records_exit_date", "sfp_exit_records", ["exit_date", "created_at", "id"]
    )
    connection = op.get_bind()
    seed_exit_categories(connection)
    seed_permissions(connection)


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM sfp_exit_records")):
        raise RuntimeError(
            "Stage 11 downgrade refused: SFP exit history exists; preserve it first."
        )
    op.drop_index("ix_sfp_exit_records_exit_date", table_name="sfp_exit_records")
    op.drop_index("ix_sfp_exit_records_category", table_name="sfp_exit_records")
    op.drop_table("sfp_exit_records")
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in VALUE_IDS.values()]},
    )
    connection.execute(sa.text("DELETE FROM reference_sets WHERE id = :id"), {"id": SET_ID})
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"), {"id": identifier}
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
