"""Record SFP interventions and beneficiary ration issues.

Revision ID: 4a9e6d1c7b32
Revises: 2c9f7e4b6a10
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "4a9e6d1c7b32"
down_revision: str | Sequence[str] | None = "2c9f7e4b6a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = {
    "sfp.interventions.read": "Read SFP intervention records",
    "sfp.interventions.create": "Record SFP interventions",
    "sfp.interventions.correct": "Correct SFP intervention records",
    "sfp.rations.read": "Read SFP ration issues",
    "sfp.rations.create": "Record SFP ration issues",
    "sfp.rations.correct": "Correct SFP ration issues",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
INTERVENTION_SET_CODE = "sfp_intervention_type"
INTERVENTIONS = (
    ("vitamin_a", "Vitamin A", 10),
    ("mebendazole", "Mebendazole", 20),
    ("measles_vaccination", "Measles vaccination", 30),
    ("epi_update", "EPI update", 40),
    ("other", "Other", 50),
)
SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + INTERVENTION_SET_CODE)
VALUE_IDS = {
    code: uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{INTERVENTION_SET_CODE}:{code}")
    for code, _, _ in INTERVENTIONS
}


def _seed_permissions(connection):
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
            raise RuntimeError("A controlled Stage 10 permission conflicts with existing data.")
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


def _seed_intervention_reference(connection):
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, code, name, description, is_system FROM reference_sets "
                "WHERE code = :code OR id = CAST(:id AS UUID)"
            ),
            {"code": INTERVENTION_SET_CODE, "id": str(SET_ID)},
        )
        .mappings()
        .all()
    )
    expected = {
        "id": SET_ID,
        "code": INTERVENTION_SET_CODE,
        "name": "SFP intervention recording categories",
        "description": (
            "Provisional source-form categories for recording only; not clinical policy."
        ),
        "is_system": True,
    }
    if rows and (len(rows) != 1 or dict(rows[0]) != expected):
        raise RuntimeError("The controlled SFP intervention reference set conflicts with data.")
    connection.execute(
        sa.text(
            "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {key: str(value) if key == "id" else value for key, value in expected.items()},
    )
    for code, label, sort_order in INTERVENTIONS:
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
        value_expected = {
            "id": identifier,
            "reference_set_id": SET_ID,
            "code": code,
            "label": label,
            "description": "Provisional source-form category; not a treatment recommendation.",
            "sort_order": sort_order,
            "is_active": True,
            "valid_from": None,
            "valid_to": None,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != value_expected):
            raise RuntimeError("A controlled SFP intervention category conflicts with data.")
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
                "description": value_expected["description"],
                "sort_order": sort_order,
            },
        )


def upgrade() -> None:
    op.create_table(
        "sfp_intervention_records",
        sa.Column("sfp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("intervention_type_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("other_description", sa.String(200), nullable=True),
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
            "other_description IS NULL OR length(btrim(other_description)) > 0",
            name=op.f("ck_sfp_intervention_records_other_description_nonblank"),
        ),
        sa.ForeignKeyConstraint(
            ["sfp_admission_id"],
            ["sfp_admissions.id"],
            name=op.f("fk_sfp_intervention_records_sfp_admission_id_sfp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["intervention_type_id"],
            ["reference_values.id"],
            name=op.f("fk_sfp_intervention_records_intervention_type_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sfp_intervention_records")),
    )
    op.create_index(
        "ix_sfp_intervention_records_admission_date",
        "sfp_intervention_records",
        ["sfp_admission_id", "occurred_on", "created_at", "id"],
    )
    op.create_table(
        "sfp_ration_issues",
        sa.Column("sfp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("distribution_date", sa.Date(), nullable=False),
        sa.Column("ration_type", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("quantity_unit", sa.String(50), nullable=False),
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
            "ration_type IS NOT NULL AND length(btrim(ration_type)) > 0",
            name=op.f("ck_sfp_ration_issues_ration_type_nonblank"),
        ),
        sa.CheckConstraint(
            "quantity > 0 AND quantity != 'NaN'::numeric "
            "AND quantity < 'Infinity'::numeric AND quantity > '-Infinity'::numeric",
            name=op.f("ck_sfp_ration_issues_quantity_valid"),
        ),
        sa.CheckConstraint(
            "quantity_unit IS NOT NULL AND length(btrim(quantity_unit)) > 0",
            name=op.f("ck_sfp_ration_issues_quantity_unit_nonblank"),
        ),
        sa.ForeignKeyConstraint(
            ["sfp_admission_id"],
            ["sfp_admissions.id"],
            name=op.f("fk_sfp_ration_issues_sfp_admission_id_sfp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sfp_ration_issues")),
    )
    op.create_index(
        "ix_sfp_ration_issues_admission_date",
        "sfp_ration_issues",
        ["sfp_admission_id", "distribution_date", "created_at", "id"],
    )
    connection = op.get_bind()
    _seed_intervention_reference(connection)
    _seed_permissions(connection)


def downgrade() -> None:
    connection = op.get_bind()
    interventions = connection.scalar(sa.text("SELECT count(*) FROM sfp_intervention_records"))
    rations = connection.scalar(sa.text("SELECT count(*) FROM sfp_ration_issues"))
    if interventions or rations:
        raise RuntimeError(
            "Stage 10 downgrade refused: SFP intervention or ration history exists; "
            "preserve or migrate it first."
        )
    op.drop_index("ix_sfp_ration_issues_admission_date", table_name="sfp_ration_issues")
    op.drop_table("sfp_ration_issues")
    op.drop_index(
        "ix_sfp_intervention_records_admission_date", table_name="sfp_intervention_records"
    )
    op.drop_table("sfp_intervention_records")
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in VALUE_IDS.values()]},
    )
    connection.execute(sa.text("DELETE FROM reference_sets WHERE id = :id"), {"id": SET_ID})
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"),
            {"id": identifier},
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
