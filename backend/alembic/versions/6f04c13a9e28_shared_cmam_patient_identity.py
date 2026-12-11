"""shared_cmam_patient_identity

Revision ID: 6f04c13a9e28
Revises: 5e93b02f8d17
Create Date: 2026-10-19 12:54:48.115473
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "6f04c13a9e28"
down_revision: str | Sequence[str] | None = "5e93b02f8d17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Source: supplied SFP operational forms as summarized in the Stage 6 brief.
# PROVISIONAL - PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION.
# No clinical lists or caregiver relationship taxonomy are seeded.
PERMISSIONS = {
    "patients.read": "Read patient identities",
    "patients.create": "Register patient identities",
    "patients.update": "Update patient identities and caregivers",
}
SEX_SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:sex")
SEX_VALUES = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-value:sex:" + code)
    for code in ("male", "female")
}
SOURCE_NOTE = (
    "PROVISIONAL \u2014 PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION. "
    "Source: supplied SFP operational forms (M/F), summarized in the Stage 6 brief."
)


def seed_required_data(connection):
    # Refuse collisions rather than relabeling or appropriating user-managed dictionaries.
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, code, is_system FROM reference_sets "
                "WHERE code = 'sex' OR id = CAST(:id AS UUID)"
            ),
            {"id": str(SEX_SET_ID)},
        )
        .mappings()
        .all()
    )
    if rows and (
        len(rows) != 1
        or rows[0]["id"] != SEX_SET_ID
        or rows[0]["code"] != "sex"
        or not rows[0]["is_system"]
    ):
        raise RuntimeError("The controlled sex reference seed conflicts with existing data.")
    connection.execute(
        sa.text(
            "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), 'sex', 'Sex', :description, true, true) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": str(SEX_SET_ID), "description": SOURCE_NOTE},
    )
    for order, (code, identifier) in enumerate(SEX_VALUES.items()):
        existing = (
            connection.execute(
                sa.text(
                    "SELECT id, reference_set_id, code FROM reference_values "
                    "WHERE (reference_set_id = CAST(:set_id AS UUID) AND code = :code) "
                    "OR id = CAST(:id AS UUID)"
                ),
                {"set_id": str(SEX_SET_ID), "code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        if existing and (
            len(existing) != 1
            or existing[0]["id"] != identifier
            or existing[0]["reference_set_id"] != SEX_SET_ID
            or existing[0]["code"] != code
        ):
            raise RuntimeError("The controlled sex value seed conflicts with existing data.")
        connection.execute(
            sa.text(
                "INSERT INTO reference_values "
                "(id, reference_set_id, code, label, description, sort_order, is_active) "
                "VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, :label, "
                ":description, :order, true) ON CONFLICT (id) DO NOTHING"
            ),
            {
                "id": str(identifier),
                "set_id": str(SEX_SET_ID),
                "code": code,
                "label": code.title(),
                "description": SOURCE_NOTE,
                "order": order,
            },
        )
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
    # Reviewed generated tables, FKs, checks and partial unique indexes.
    op.create_table(
        "caregivers",
        sa.Column("phone_number", sa.String(length=40), nullable=True),
        sa.Column("phone_normalized", sa.String(length=40), nullable=True),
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
        sa.Column("first_name", sa.String(length=100), nullable=False),
        sa.Column("middle_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=False),
        sa.Column("first_name_normalized", sa.String(length=600), nullable=False),
        sa.Column("middle_name_normalized", sa.String(length=600), nullable=True),
        sa.Column("last_name_normalized", sa.String(length=600), nullable=False),
        sa.CheckConstraint(
            "length(btrim(first_name)) > 0", name=op.f("ck_caregivers_first_name_nonblank")
        ),
        sa.CheckConstraint(
            "length(btrim(last_name)) > 0", name=op.f("ck_caregivers_last_name_nonblank")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_caregivers")),
    )
    op.create_index(
        "ix_caregivers_first_name", "caregivers", ["first_name_normalized"], unique=False
    )
    op.create_index("ix_caregivers_last_name", "caregivers", ["last_name_normalized"], unique=False)
    op.create_index("ix_caregivers_phone", "caregivers", ["phone_normalized"], unique=False)
    op.create_table(
        "patients",
        sa.Column("sex_reference_value_id", sa.Uuid(), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("registration_location_id", sa.Uuid(), nullable=False),
        sa.Column("registered_by_user_id", sa.Uuid(), nullable=False),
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
        sa.Column("first_name", sa.String(length=100), nullable=False),
        sa.Column("middle_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=False),
        sa.Column("first_name_normalized", sa.String(length=600), nullable=False),
        sa.Column("middle_name_normalized", sa.String(length=600), nullable=True),
        sa.Column("last_name_normalized", sa.String(length=600), nullable=False),
        sa.CheckConstraint(
            "date_of_birth IS NULL OR date_of_birth <= "
            "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date",
            name=op.f("ck_patients_dob_not_future"),
        ),
        sa.CheckConstraint(
            "length(btrim(first_name)) > 0", name=op.f("ck_patients_first_name_nonblank")
        ),
        sa.CheckConstraint(
            "length(btrim(last_name)) > 0", name=op.f("ck_patients_last_name_nonblank")
        ),
        sa.ForeignKeyConstraint(
            ["registered_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_patients_registered_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["registration_location_id"],
            ["locations.id"],
            name=op.f("fk_patients_registration_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sex_reference_value_id"],
            ["reference_values.id"],
            name=op.f("fk_patients_sex_reference_value_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patients")),
    )
    op.create_index("ix_patients_created", "patients", ["created_at", "id"], unique=False)
    op.create_index("ix_patients_dob", "patients", ["date_of_birth"], unique=False)
    op.create_index("ix_patients_first_name", "patients", ["first_name_normalized"], unique=False)
    op.create_index("ix_patients_last_name", "patients", ["last_name_normalized"], unique=False)
    op.create_index(
        "ix_patients_registration", "patients", ["registration_location_id"], unique=False
    )
    op.create_index("ix_patients_sex", "patients", ["sex_reference_value_id"], unique=False)
    op.create_table(
        "patient_caregivers",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("caregiver_id", sa.Uuid(), nullable=False),
        sa.Column(
            "is_primary_contact", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "linked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("linked_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("end_reason", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(ended_at IS NULL AND ended_by_user_id IS NULL AND end_reason IS NULL) OR "
            "(ended_at IS NOT NULL AND ended_by_user_id IS NOT NULL "
            "AND end_reason IS NOT NULL AND length(btrim(end_reason)) > 0)",
            name=op.f("ck_patient_caregivers_end_consistent"),
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= linked_at",
            name=op.f("ck_patient_caregivers_end_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["caregiver_id"],
            ["caregivers.id"],
            name=op.f("fk_patient_caregivers_caregiver_id_caregivers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ended_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_patient_caregivers_ended_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["linked_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_patient_caregivers_linked_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_patient_caregivers_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_caregivers")),
    )
    op.create_index(
        "ix_patient_caregivers_caregiver_active",
        "patient_caregivers",
        ["caregiver_id", "ended_at"],
        unique=False,
    )
    op.create_index(
        "ix_patient_caregivers_patient_history",
        "patient_caregivers",
        ["patient_id", "linked_at", "id"],
        unique=False,
    )
    op.create_index(
        "uq_patient_caregivers_active_pair",
        "patient_caregivers",
        ["patient_id", "caregiver_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index(
        "uq_patient_caregivers_active_primary",
        "patient_caregivers",
        ["patient_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL AND is_primary_contact"),
    )
    seed_required_data(op.get_bind())


def downgrade() -> None:
    # Reviewed generated tables, FKs, checks and partial unique indexes.
    op.drop_index(
        "uq_patient_caregivers_active_primary",
        table_name="patient_caregivers",
        postgresql_where=sa.text("ended_at IS NULL AND is_primary_contact"),
    )
    op.drop_index(
        "uq_patient_caregivers_active_pair",
        table_name="patient_caregivers",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_index("ix_patient_caregivers_patient_history", table_name="patient_caregivers")
    op.drop_index("ix_patient_caregivers_caregiver_active", table_name="patient_caregivers")
    op.drop_table("patient_caregivers")
    op.drop_index("ix_patients_sex", table_name="patients")
    op.drop_index("ix_patients_registration", table_name="patients")
    op.drop_index("ix_patients_last_name", table_name="patients")
    op.drop_index("ix_patients_first_name", table_name="patients")
    op.drop_index("ix_patients_dob", table_name="patients")
    op.drop_index("ix_patients_created", table_name="patients")
    op.drop_table("patients")
    op.drop_index("ix_caregivers_phone", table_name="caregivers")
    op.drop_index("ix_caregivers_last_name", table_name="caregivers")
    op.drop_index("ix_caregivers_first_name", table_name="caregivers")
    op.drop_table("caregivers")
    for identifier in SEX_VALUES.values():
        op.execute(
            sa.text("DELETE FROM reference_values WHERE id = CAST(:id AS UUID)").bindparams(
                id=str(identifier)
            )
        )
    op.execute(
        sa.text("DELETE FROM reference_sets WHERE id = CAST(:id AS UUID)").bindparams(
            id=str(SEX_SET_ID)
        )
    )
    for code in PERMISSIONS:
        op.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ).bindparams(code=code)
        )
        op.execute(sa.text("DELETE FROM permissions WHERE code = :code").bindparams(code=code))
    # Immutable audit rows are intentionally retained, including patient resource UUIDs.
