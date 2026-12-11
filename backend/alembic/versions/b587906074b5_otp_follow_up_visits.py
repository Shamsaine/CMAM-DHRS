"""Record OTP follow-up card (page 2) visits against OTP admissions.

Revision ID: b587906074b5
Revises: d4229f3cb64a
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "b587906074b5"
down_revision: str | Sequence[str] | None = "d4229f3cb64a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROVISIONAL = (
    "Provisional recording value transcribed from the OTP Treatment and Follow-up Card (page 2); "
    "pending current programme validation. Not a clinical rule and has no automatic effect."
)
# Set code -> (name, values as (code, label, sort order, verbatim source meaning or None)).
REFERENCE_SETS = {
    "otp_rutf_test": (
        "OTP RUTF appetite test results",
        (("passed", "Passed", 10, None), ("failed", "Failed", 20, None)),
    ),
    "otp_visit_outcome": (
        "OTP follow-up visit outcomes",
        (
            ("ok_continue", "OK = Continue", 10, "Continue"),
            ("absent", "A = Absent", 20, "Absent"),
            (
                "defaulter",
                "DF = Defaulter",
                30,
                "Defaulter (Absent for 2 consecutive visits and confirmed by a home visit)",
            ),
            ("transfer", "T = Transfer", 40, "Transfer"),
            ("refused_referral", "RR = Refused referral", 50, "Refused referral"),
            ("cured", "C = Cured", 60, "Cured"),
            ("non_responder", "NR = Non-responder", 70, "Non-responder"),
            ("home_visit", "HV = Home visit", 80, "Home visit"),
            ("died", "D = Died", 90, "Died"),
        ),
    ),
}
SET_IDS = {code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + code) for code in REFERENCE_SETS}
VALUE_IDS = {
    (set_code, code): uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{set_code}:{code}")
    for set_code, (_, values) in REFERENCE_SETS.items()
    for code, _, _, _ in values
}
PERMISSIONS = {
    "otp.visits.read": "Read OTP follow-up visits",
    "otp.visits.create": "Record OTP follow-up visits",
    "otp.visits.correct": "Correct OTP follow-up visits",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
SET_DESCRIPTION = "Provisional OTP follow-up source-form values pending programme validation."


def _description(meaning):
    return f"Source meaning: {meaning}. {PROVISIONAL}" if meaning else PROVISIONAL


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
        for code, label, sort_order, meaning in values:
            identifier = VALUE_IDS[(set_code, code)]
            description = _description(meaning)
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
                "description": description,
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
                    "description": description,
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
        name=op.f(f"fk_otp_follow_up_visits_{column}_reference_values"),
        ondelete="RESTRICT",
    )


def _check(condition, name):
    return sa.CheckConstraint(condition, name=op.f(f"ck_otp_follow_up_visits_{name}"))


def upgrade() -> None:
    op.create_table(
        "otp_follow_up_visits",
        sa.Column("otp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("week_number", sa.Integer(), nullable=True),
        sa.Column("bilateral_pitting_oedema_id", sa.Uuid(), nullable=True),
        sa.Column("muac_cm", sa.Numeric(5, 2), nullable=True),
        sa.Column("weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("height_length_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("wfh_as_recorded", sa.String(50), nullable=True),
        sa.Column("diarrhoea_days", sa.Integer(), nullable=True),
        sa.Column("vomiting_days", sa.Integer(), nullable=True),
        sa.Column("fever_days", sa.Integer(), nullable=True),
        sa.Column("cough_days", sa.Integer(), nullable=True),
        sa.Column("temperature_c", sa.Numeric(4, 1), nullable=True),
        sa.Column("respiratory_rate_per_min", sa.Integer(), nullable=True),
        sa.Column("dehydrated", sa.Boolean(), nullable=True),
        sa.Column("anaemia_palmar_pallor_as_recorded", sa.String(50), nullable=True),
        sa.Column("skin_infection", sa.Boolean(), nullable=True),
        sa.Column("rutf_test_id", sa.Uuid(), nullable=True),
        sa.Column("action_needed", sa.Boolean(), nullable=True),
        sa.Column("other_medication", sa.Text(), nullable=True),
        sa.Column("examiner_name", sa.String(200), nullable=True),
        sa.Column("visit_outcome_id", sa.Uuid(), nullable=True),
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
        _check("week_number IS NULL OR week_number >= 0", "week_nonnegative"),
        _check(_finite_nonnegative("muac_cm"), "muac_valid"),
        _check(_finite_nonnegative("weight_kg"), "weight_valid"),
        _check(_finite_nonnegative("height_length_cm"), "height_length_valid"),
        _check(_nonblank("wfh_as_recorded"), "wfh_as_recorded_nonblank"),
        _check(
            "(diarrhoea_days IS NULL OR diarrhoea_days >= 0) "
            "AND (vomiting_days IS NULL OR vomiting_days >= 0) "
            "AND (fever_days IS NULL OR fever_days >= 0) "
            "AND (cough_days IS NULL OR cough_days >= 0)",
            "history_days_nonnegative",
        ),
        _check(_finite_nonnegative("temperature_c"), "temperature_valid"),
        _check(
            "respiratory_rate_per_min IS NULL OR respiratory_rate_per_min >= 0",
            "respiratory_rate_nonnegative",
        ),
        _check(_nonblank("anaemia_palmar_pallor_as_recorded"), "anaemia_pallor_nonblank"),
        _check(
            "other_medication IS NULL OR (length(btrim(other_medication)) > 0 "
            "AND length(other_medication) <= 500)",
            "other_medication_valid",
        ),
        _check(_nonblank("examiner_name"), "examiner_name_nonblank"),
        sa.ForeignKeyConstraint(
            ["otp_admission_id"],
            ["otp_admissions.id"],
            name=op.f("fk_otp_follow_up_visits_otp_admission_id_otp_admissions"),
            ondelete="RESTRICT",
        ),
        _reference_fk("bilateral_pitting_oedema_id"),
        _reference_fk("rutf_test_id"),
        _reference_fk("visit_outcome_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_follow_up_visits")),
    )
    op.create_index(
        "ix_otp_follow_up_visits_admission_date",
        "otp_follow_up_visits",
        ["otp_admission_id", "visit_date", "id"],
    )
    op.create_index("ix_otp_follow_up_visits_outcome", "otp_follow_up_visits", ["visit_outcome_id"])
    op.create_index(
        "ix_otp_follow_up_visits_oedema", "otp_follow_up_visits", ["bilateral_pitting_oedema_id"]
    )
    op.create_index("ix_otp_follow_up_visits_rutf_test", "otp_follow_up_visits", ["rutf_test_id"])
    connection = op.get_bind()
    seed_reference_sets(connection)
    seed_permissions(connection)


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM otp_follow_up_visits")):
        raise RuntimeError(
            "Stage 13 downgrade refused: OTP follow-up visit history exists; preserve it first."
        )
    for index in (
        "ix_otp_follow_up_visits_rutf_test",
        "ix_otp_follow_up_visits_oedema",
        "ix_otp_follow_up_visits_outcome",
        "ix_otp_follow_up_visits_admission_date",
    ):
        op.drop_index(index, table_name="otp_follow_up_visits")
    op.drop_table("otp_follow_up_visits")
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
