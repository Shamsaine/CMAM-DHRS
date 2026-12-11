"""Record OTP Treatment Card admissions on the outpatient_care component enrollment.

Revision ID: d4229f3cb64a
Revises: 6b18c3d9a542
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "d4229f3cb64a"
down_revision: str | Sequence[str] | None = "6b18c3d9a542"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE_NOTE = (
    "Provisional recording value transcribed from the OTP Treatment and Follow-up Card "
    "(page 1); pending current programme validation. Not a clinical rule or eligibility "
    "criterion."
)
# Set code -> (name, values as (code, source label, sort order)). Labels preserve the form.
REFERENCE_SETS = {
    "otp_admission_type": (
        "OTP admission types",
        (
            ("new_case", "New Case", 10),
            ("relapse", "Relapse", 20),
            ("returned_defaulter", "Returned Defaulter", 30),
        ),
    ),
    "otp_admission_route": (
        "OTP admission routes",
        (
            ("from_routine_or_community_health_days", "From Routine or Community Health Days", 10),
            ("from_stabilisation_centre", "From Stabilisation Centre", 20),
            ("stabilisation_centre_refusal", "Stabilisation Centre Refusal", 30),
        ),
    ),
    "otp_referral_source": (
        "OTP referral sources",
        (
            ("community_volunteer", "Community Volunteer", 10),
            ("other", "Other (neighbours etc.)", 20),
            ("self_referred", "Self-referred", 30),
        ),
    ),
    "otp_bilateral_pitting_oedema": (
        "OTP bilateral pitting oedema grades",
        (
            ("plus", "+", 10),
            ("plus_plus", "++", 20),
            ("plus_plus_plus", "+++", 30),
        ),
    ),
}
SET_IDS = {code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + code) for code in REFERENCE_SETS}
VALUE_IDS = {
    (set_code, code): uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{set_code}:{code}")
    for set_code, (_, values) in REFERENCE_SETS.items()
    for code, _, _ in values
}
PERMISSIONS = {
    "otp.admissions.read": "Read OTP admissions",
    "otp.admissions.create": "Create OTP admissions",
    "otp.admissions.correct": "Correct OTP admission details",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
SET_DESCRIPTION = "Provisional OTP source-form recording values pending programme validation."
PRIOR_AUDIT_CATEGORIES = (
    "'authentication','staff','access','location','reference_data','system','cmam','sfp'"
)


def _finite_nonnegative(column):
    return (
        f"{column} IS NULL OR ({column} >= 0 AND {column} != 'NaN'::numeric "
        f"AND {column} < 'Infinity'::numeric)"
    )


def _nonblank(column):
    return f"{column} IS NULL OR length(btrim({column})) > 0"


def seed_reference_sets(connection):
    for set_code, (name, values) in REFERENCE_SETS.items():
        set_id = SET_IDS[set_code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system FROM reference_sets "
                    "WHERE code = :code OR id = CAST(:id AS UUID)"
                ),
                {"code": set_code, "id": str(set_id)},
            )
            .mappings()
            .all()
        )
        expected_set = {
            "id": set_id,
            "code": set_code,
            "name": name,
            "description": SET_DESCRIPTION,
            "is_system": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected_set):
            raise RuntimeError(f"The controlled reference set {set_code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
                "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(set_id), "code": set_code, "name": name, "description": SET_DESCRIPTION},
        )
        for code, label, sort_order in values:
            identifier = VALUE_IDS[(set_code, code)]
            rows = (
                connection.execute(
                    sa.text(
                        "SELECT id, reference_set_id, code, label, description, sort_order, "
                        "is_active, valid_from, valid_to FROM reference_values "
                        "WHERE (reference_set_id = CAST(:set_id AS UUID) AND code = :code) "
                        "OR id = CAST(:id AS UUID)"
                    ),
                    {"set_id": str(set_id), "code": code, "id": str(identifier)},
                )
                .mappings()
                .all()
            )
            expected_value = {
                "id": identifier,
                "reference_set_id": set_id,
                "code": code,
                "label": label,
                "description": SOURCE_NOTE,
                "sort_order": sort_order,
                "is_active": True,
                "valid_from": None,
                "valid_to": None,
            }
            if rows and (len(rows) != 1 or dict(rows[0]) != expected_value):
                raise RuntimeError(f"The controlled value {set_code}.{code} conflicts with data.")
            connection.execute(
                sa.text(
                    "INSERT INTO reference_values "
                    "(id, reference_set_id, code, label, description, sort_order, is_active) "
                    "VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, :label, "
                    ":description, :sort_order, true) ON CONFLICT (id) DO NOTHING"
                ),
                {
                    "id": str(identifier),
                    "set_id": str(set_id),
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
            raise RuntimeError(f"The controlled OTP permission {code!r} conflicts with data.")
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


def _reference_fk(column):
    return sa.ForeignKeyConstraint(
        [column],
        ["reference_values.id"],
        name=op.f(f"fk_otp_admissions_{column}_reference_values"),
        ondelete="RESTRICT",
    )


def _audit_categories(allowed):
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    op.create_check_constraint("category_valid", "audit_events", f"category IN ({allowed})")


def upgrade() -> None:
    # OTP audit rows get their own category, as Stage 7/8 did for cmam and sfp. Only the
    # check constraint changes; no audit row is modified.
    _audit_categories(PRIOR_AUDIT_CATEGORIES + ",'otp'")
    op.create_table(
        "otp_admissions",
        sa.Column("component_enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("otp_registration_number", sa.String(100), nullable=True),
        sa.Column("age_months", sa.Integer(), nullable=True),
        sa.Column("distance_to_home_hours", sa.Numeric(5, 2), nullable=True),
        sa.Column("referral_source_id", sa.Uuid(), nullable=True),
        sa.Column("referrer_name", sa.String(200), nullable=True),
        sa.Column("admission_type_id", sa.Uuid(), nullable=True),
        sa.Column("admission_route_id", sa.Uuid(), nullable=True),
        sa.Column("readmission_relapse", sa.Boolean(), nullable=True),
        sa.Column("additional_information", sa.Text(), nullable=True),
        sa.Column("bilateral_pitting_oedema_id", sa.Uuid(), nullable=True),
        sa.Column("muac_cm", sa.Numeric(5, 2), nullable=True),
        sa.Column("weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("height_length_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("wfh_as_recorded", sa.String(50), nullable=True),
        sa.Column(
            "admission_criterion_oedema",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "admission_criterion_muac",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "admission_criterion_wfh",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("admission_criterion_other", sa.String(200), nullable=True),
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
            _nonblank("otp_registration_number"),
            name=op.f("ck_otp_admissions_registration_number_nonblank"),
        ),
        sa.CheckConstraint(
            "age_months IS NULL OR age_months >= 0",
            name=op.f("ck_otp_admissions_age_months_nonnegative"),
        ),
        sa.CheckConstraint(
            _finite_nonnegative("distance_to_home_hours"),
            name=op.f("ck_otp_admissions_distance_valid"),
        ),
        sa.CheckConstraint(
            _nonblank("referrer_name"), name=op.f("ck_otp_admissions_referrer_name_nonblank")
        ),
        sa.CheckConstraint(
            "additional_information IS NULL OR (length(btrim(additional_information)) > 0 "
            "AND length(additional_information) <= 2000)",
            name=op.f("ck_otp_admissions_additional_information_valid"),
        ),
        sa.CheckConstraint(
            _finite_nonnegative("muac_cm"), name=op.f("ck_otp_admissions_muac_valid")
        ),
        sa.CheckConstraint(
            _finite_nonnegative("weight_kg"), name=op.f("ck_otp_admissions_weight_valid")
        ),
        sa.CheckConstraint(
            _finite_nonnegative("height_length_cm"),
            name=op.f("ck_otp_admissions_height_length_valid"),
        ),
        sa.CheckConstraint(
            _nonblank("wfh_as_recorded"), name=op.f("ck_otp_admissions_wfh_as_recorded_nonblank")
        ),
        sa.CheckConstraint(
            _nonblank("admission_criterion_other"),
            name=op.f("ck_otp_admissions_criterion_other_nonblank"),
        ),
        sa.ForeignKeyConstraint(
            ["component_enrollment_id"],
            ["component_enrollments.id"],
            name=op.f("fk_otp_admissions_component_enrollment_id_component_enrollments"),
            ondelete="RESTRICT",
        ),
        _reference_fk("referral_source_id"),
        _reference_fk("admission_type_id"),
        _reference_fk("admission_route_id"),
        _reference_fk("bilateral_pitting_oedema_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_admissions")),
        sa.UniqueConstraint(
            "component_enrollment_id", name=op.f("uq_otp_admissions_component_enrollment_id")
        ),
    )
    op.create_index(
        "ix_otp_admissions_registration_number",
        "otp_admissions",
        ["otp_registration_number"],
        postgresql_where=sa.text("otp_registration_number IS NOT NULL"),
    )
    op.create_index("ix_otp_admissions_admission_type", "otp_admissions", ["admission_type_id"])
    op.create_index("ix_otp_admissions_admission_route", "otp_admissions", ["admission_route_id"])
    op.create_index("ix_otp_admissions_referral_source", "otp_admissions", ["referral_source_id"])
    op.create_index("ix_otp_admissions_oedema", "otp_admissions", ["bilateral_pitting_oedema_id"])
    connection = op.get_bind()
    seed_reference_sets(connection)
    seed_permissions(connection)


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM otp_admissions")):
        raise RuntimeError(
            "Stage 12 downgrade refused: OTP admission history exists; preserve it first."
        )
    for index in (
        "ix_otp_admissions_oedema",
        "ix_otp_admissions_referral_source",
        "ix_otp_admissions_admission_route",
        "ix_otp_admissions_admission_type",
        "ix_otp_admissions_registration_number",
    ):
        op.drop_index(index, table_name="otp_admissions")
    op.drop_table("otp_admissions")
    has_history = connection.scalar(
        sa.text("SELECT 1 FROM audit_events WHERE category = 'otp' LIMIT 1")
    )
    # Immutable audit rows survive downgrade, so keep their category valid if any exist.
    _audit_categories(PRIOR_AUDIT_CATEGORIES + (",'otp'" if has_history else ""))
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in VALUE_IDS.values()]},
    )
    connection.execute(
        sa.text("DELETE FROM reference_sets WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in SET_IDS.values()]},
    )
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"), {"id": identifier}
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
