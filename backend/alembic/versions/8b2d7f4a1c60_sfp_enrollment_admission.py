"""SFP admission details, controlled entry categories and permissions.

Revision ID: 8b2d7f4a1c60
Revises: 7a41c8d2e9f0
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "8b2d7f4a1c60"
down_revision: str | Sequence[str] | None = "7a41c8d2e9f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENTRY_SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:sfp_entry_category")
ENTRY_CATEGORIES = (
    ("direct_new_admission", "Direct new admission"),
    (
        "referral_from_inpatient_or_outpatient_care",
        "New admission referred from inpatient or outpatient care",
    ),
    ("referral_from_other_sfp_site", "Referred from another SFP site"),
    ("readmission_after_defaulting", "Readmission after defaulting"),
)
ENTRY_VALUE_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-value:sfp_entry_category:" + code)
    for code, _ in ENTRY_CATEGORIES
}
ENTRY_SOURCE_NOTE = (
    "Entry categories transcribed from the supplied Stage 8 treatment-card source summary. "
    "PROVISIONAL — PENDING CURRENT NATIONAL PROGRAMME / STAKEHOLDER VALIDATION."
)
PERMISSIONS = {
    "sfp.admissions.read": "Read SFP admissions",
    "sfp.admissions.create": "Create SFP admissions",
    "sfp.admissions.correct": "Correct SFP admission details",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}


def seed_entry_categories(connection):
    set_rows = (
        connection.execute(
            sa.text(
                "SELECT id, code, name, description, is_system, is_active "
                "FROM reference_sets WHERE code = 'sfp_entry_category' OR id = CAST(:id AS UUID)"
            ),
            {"id": str(ENTRY_SET_ID)},
        )
        .mappings()
        .all()
    )
    expected_set = {
        "id": ENTRY_SET_ID,
        "code": "sfp_entry_category",
        "name": "SFP entry category",
        "description": ENTRY_SOURCE_NOTE,
        "is_system": True,
        "is_active": True,
    }
    if set_rows and (len(set_rows) != 1 or dict(set_rows[0]) != expected_set):
        raise RuntimeError("The controlled SFP entry-category set conflicts with existing data.")
    connection.execute(
        sa.text(
            "INSERT INTO reference_sets "
            "(id, code, name, description, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {
            "id": str(ENTRY_SET_ID),
            "code": expected_set["code"],
            "name": expected_set["name"],
            "description": ENTRY_SOURCE_NOTE,
        },
    )
    for sort_order, (code, label) in enumerate(ENTRY_CATEGORIES):
        identifier = ENTRY_VALUE_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, reference_set_id, code, label, description, sort_order, is_active "
                    "FROM reference_values WHERE "
                    "(reference_set_id = CAST(:set_id AS UUID) AND code = :code) "
                    "OR id = CAST(:id AS UUID)"
                ),
                {"set_id": str(ENTRY_SET_ID), "code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        expected = {
            "id": identifier,
            "reference_set_id": ENTRY_SET_ID,
            "code": code,
            "label": label,
            "description": ENTRY_SOURCE_NOTE,
            "sort_order": sort_order,
            "is_active": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected):
            raise RuntimeError("A controlled SFP entry-category seed conflicts with existing data.")
        connection.execute(
            sa.text(
                "INSERT INTO reference_values "
                "(id, reference_set_id, code, label, description, sort_order, is_active) "
                "VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, :label, "
                ":description, :sort_order, true) ON CONFLICT (id) DO NOTHING"
            ),
            {
                "id": str(identifier),
                "set_id": str(ENTRY_SET_ID),
                "code": code,
                "label": label,
                "description": ENTRY_SOURCE_NOTE,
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
            raise RuntimeError("A controlled SFP permission conflicts with existing data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        # System administrators retain the platform-wide administrative permission set.
        # No clinical or admission permission is assigned to any other role.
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
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    op.create_check_constraint(
        "category_valid",
        "audit_events",
        "category IN ('authentication','staff','access','location','reference_data','system',"
        "'cmam','sfp')",
    )
    op.create_table(
        "sfp_admissions",
        sa.Column("component_enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("sfp_registration_number", sa.String(100), nullable=True),
        sa.Column("entry_category_id", sa.Uuid(), nullable=False),
        sa.Column("age_at_admission", sa.Text(), nullable=True),
        sa.Column("weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("height_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("muac_mm", sa.Integer(), nullable=True),
        sa.Column("wfh_value", sa.Numeric(7, 3), nullable=True),
        sa.Column("wfh_reference_standard", sa.String(32), nullable=True),
        sa.Column("community", sa.String(200), nullable=True),
        sa.Column("community_leader_name", sa.String(200), nullable=True),
        sa.Column("caregiver_relationship_id", sa.Uuid(), nullable=True),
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
            "sfp_registration_number IS NULL OR length(btrim(sfp_registration_number)) > 0",
            name=op.f("ck_sfp_admissions_registration_number_nonblank"),
        ),
        sa.CheckConstraint(
            "weight_kg IS NULL OR weight_kg >= 0", name=op.f("ck_sfp_admissions_weight_nonnegative")
        ),
        sa.CheckConstraint(
            "height_cm IS NULL OR height_cm >= 0", name=op.f("ck_sfp_admissions_height_nonnegative")
        ),
        sa.CheckConstraint(
            "muac_mm IS NULL OR muac_mm >= 0", name=op.f("ck_sfp_admissions_muac_nonnegative")
        ),
        sa.CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)",
            name=op.f("ck_sfp_admissions_wfh_standard_consistent"),
        ),
        sa.CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name=op.f("ck_sfp_admissions_wfh_standard_valid"),
        ),
        sa.CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name=op.f("ck_sfp_admissions_wfh_nchs_nonnegative"),
        ),
        sa.ForeignKeyConstraint(
            ["component_enrollment_id"],
            ["component_enrollments.id"],
            name=op.f("fk_sfp_admissions_component_enrollment_id_component_enrollments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["entry_category_id"],
            ["reference_values.id"],
            name=op.f("fk_sfp_admissions_entry_category_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["caregiver_relationship_id"],
            ["patient_caregivers.id"],
            name=op.f("fk_sfp_admissions_caregiver_relationship_id_patient_caregivers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sfp_admissions")),
        sa.UniqueConstraint(
            "component_enrollment_id", name=op.f("uq_sfp_admissions_component_enrollment_id")
        ),
    )
    op.create_index("ix_sfp_admissions_entry_category", "sfp_admissions", ["entry_category_id"])
    op.create_index("ix_sfp_admissions_caregiver", "sfp_admissions", ["caregiver_relationship_id"])
    op.create_index(
        "ix_sfp_admissions_registration_number",
        "sfp_admissions",
        ["sfp_registration_number"],
        postgresql_where=sa.text("sfp_registration_number IS NOT NULL"),
    )
    connection = op.get_bind()
    seed_entry_categories(connection)
    seed_permissions(connection)


def downgrade() -> None:
    op.drop_index("ix_sfp_admissions_registration_number", table_name="sfp_admissions")
    op.drop_index("ix_sfp_admissions_caregiver", table_name="sfp_admissions")
    op.drop_index("ix_sfp_admissions_entry_category", table_name="sfp_admissions")
    op.drop_table("sfp_admissions")

    connection = op.get_bind()
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"),
            {"id": identifier},
        )
        connection.execute(
            sa.text("DELETE FROM permissions WHERE id = :id"),
            {"id": identifier},
        )
    for identifier in ENTRY_VALUE_IDS.values():
        connection.execute(
            sa.text("DELETE FROM reference_values WHERE id = :id"),
            {"id": identifier},
        )
    connection.execute(
        sa.text("DELETE FROM reference_sets WHERE id = CAST(:id AS UUID)"),
        {"id": str(ENTRY_SET_ID)},
    )

    has_sfp_events = connection.scalar(
        sa.text("SELECT 1 FROM audit_events WHERE category='sfp' LIMIT 1")
    )
    categories = (
        "'authentication','staff','access','location','reference_data','system','cmam','sfp'"
        if has_sfp_events
        else "'authentication','staff','access','location','reference_data','system','cmam'"
    )
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    op.create_check_constraint("category_valid", "audit_events", f"category IN ({categories})")
