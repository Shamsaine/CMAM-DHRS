"""Record OTP exits (Table 7.2 discharge categories) and link OTP readmissions.

Revision ID: 9d41f6b2c7e3
Revises: 7c3e5d19a2b8

Adds ``otp_exit_records`` (one per OTP admission), the controlled set ``ng_otp_exit_category``
with exactly the four Table 7.2 discharge categories (FMoH CMAM National Operational Guidelines
2010, p.66 [PDF 57]), ``otp_admissions.previous_otp_admission_id`` and four permissions granted to
system_administrator only. Transfers and refusal of transfer are not discharges (Table 7.2,
Figure 7.1, p.46) and are not exit categories. The audit category check already allows ``otp``
and ``cmam``, so no audit constraint changes.
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "9d41f6b2c7e3"
down_revision: str | Sequence[str] | None = "7c3e5d19a2b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXITS = "otp_exit_records"
ADMISSIONS = "otp_admissions"
SET_CODE = "ng_otp_exit_category"
SET_NAME = "Nigerian OTP discharge (exit) categories"
SET_DESCRIPTION = (
    "Table 7.2 discharge categories from OTP (FMoH 2010, p.66). Chosen by staff; never derived."
)
SOURCE = "FMoH CMAM National Operational Guidelines 2010, Table 7.2 (p.66 [PDF 57])"
# (code, label as printed in Table 7.2, definition as printed)
EXIT_CATEGORIES = (
    ("recovered", "Recovered", "Meet the discharge criteria"),
    (
        "defaulter",
        "Defaulter",
        "Absent during three consecutive visits (declared DEFAULTER at third absence)",
    ),
    ("died", "Death", "Died during treatment in OTP or during transit to SC"),
    (
        "non_recovered",
        "Non recovered",
        "Did not meet the discharge recovered criteria after four months in treatment",
    ),
)
SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + SET_CODE)
VALUE_IDS = {
    code: uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{SET_CODE}:{code}")
    for code, _, _ in EXIT_CATEGORIES
}
PERMISSIONS = {
    "otp.exits.read": "Read OTP exits",
    "otp.exits.create": "Record OTP exits",
    "otp.exits.correct": "Correct OTP exits",
    "cmam.episodes.close": "Close CMAM Episodes with no active enrollment",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
NEW_EVENT_CODES = ("OTP.EXIT_RECORDED", "OTP.EXIT_CORRECTED", "CMAM.EPISODE_CLOSE_DATE_CORRECTED")


def _description(definition):
    return f"Table 7.2 definition: {definition}. Source: {SOURCE}. Recording only."


def seed_reference_set(connection):
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, code, name, description, is_system FROM reference_sets "
                "WHERE code = :code OR id = CAST(:id AS UUID)"
            ),
            {"code": SET_CODE, "id": str(SET_ID)},
        )
        .mappings()
        .all()
    )
    expected_set = {
        "id": SET_ID,
        "code": SET_CODE,
        "name": SET_NAME,
        "description": SET_DESCRIPTION,
        "is_system": True,
    }
    if rows and (len(rows) != 1 or dict(rows[0]) != expected_set):
        raise RuntimeError(f"The controlled reference set {SET_CODE!r} conflicts with data.")
    connection.execute(
        sa.text(
            "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
            "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": str(SET_ID), "code": SET_CODE, "name": SET_NAME, "description": SET_DESCRIPTION},
    )
    for position, (code, label, definition) in enumerate(EXIT_CATEGORIES, start=1):
        identifier = VALUE_IDS[code]
        description = _description(definition)
        sort_order = position * 10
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
            "description": description,
            "sort_order": sort_order,
            "is_active": True,
            "valid_from": None,
            "valid_to": None,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected_value):
            raise RuntimeError(f"The controlled value {SET_CODE}.{code} conflicts with data.")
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
            raise RuntimeError(f"The controlled permission {code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        # Granted to system_administrator only, as in Stages 12-14.
        connection.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
                "WHERE r.code = 'system_administrator' AND p.code = :code "
                "ON CONFLICT DO NOTHING"
            ),
            {"code": code},
        )


def _bounded(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) > 0 AND length({column}) <= {maximum})"


def upgrade() -> None:
    op.create_table(
        EXITS,
        sa.Column("otp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("exit_category_id", sa.Uuid(), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=False),
        sa.Column("final_visit_id", sa.Uuid(), nullable=True),
        sa.Column("discharge_rutf_sachets", sa.Integer(), nullable=True),
        sa.Column("referred_to_sfp", sa.Boolean(), nullable=True),
        sa.Column("cause_of_death_as_recorded", sa.String(500), nullable=True),
        sa.Column("default_reason_as_recorded", sa.String(500), nullable=True),
        sa.Column(
            "episode_closed_by_exit",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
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
            "discharge_rutf_sachets IS NULL OR discharge_rutf_sachets >= 0",
            name=op.f("ck_otp_exit_records_rutf_sachets_nonnegative"),
        ),
        sa.CheckConstraint(
            _bounded("cause_of_death_as_recorded", 500),
            name=op.f("ck_otp_exit_records_cause_of_death_valid"),
        ),
        sa.CheckConstraint(
            _bounded("default_reason_as_recorded", 500),
            name=op.f("ck_otp_exit_records_default_reason_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["otp_admission_id"],
            ["otp_admissions.id"],
            name=op.f("fk_otp_exit_records_otp_admission_id_otp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["exit_category_id"],
            ["reference_values.id"],
            name=op.f("fk_otp_exit_records_exit_category_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["final_visit_id"],
            ["otp_follow_up_visits.id"],
            name=op.f("fk_otp_exit_records_final_visit_id_otp_follow_up_visits"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_otp_exit_records_recorded_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_exit_records")),
        sa.UniqueConstraint("otp_admission_id", name=op.f("uq_otp_exit_records_otp_admission_id")),
    )
    op.create_index("ix_otp_exit_records_category", EXITS, ["exit_category_id"])
    op.create_index("ix_otp_exit_records_final_visit", EXITS, ["final_visit_id"])
    op.create_index("ix_otp_exit_records_exit_date", EXITS, ["exit_date", "id"])

    op.add_column(ADMISSIONS, sa.Column("previous_otp_admission_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_otp_admissions_previous_otp_admission_id_otp_admissions"),
        ADMISSIONS,
        ADMISSIONS,
        ["previous_otp_admission_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "previous_not_self",
        ADMISSIONS,
        "previous_otp_admission_id IS NULL OR previous_otp_admission_id != id",
    )
    op.create_index("ix_otp_admissions_previous", ADMISSIONS, ["previous_otp_admission_id"])

    connection = op.get_bind()
    seed_reference_set(connection)
    seed_permissions(connection)


def _refuse_downgrade(connection):
    # Most specific first, so each reason is reported (and testable) on its own.
    checks = (
        (
            "SELECT count(*) FROM otp_exit_records WHERE episode_closed_by_exit",
            "CMAM Episodes closed by an OTP exit exist",
        ),
        (
            "SELECT count(*) FROM otp_admissions WHERE previous_otp_admission_id IS NOT NULL",
            "OTP readmission links exist",
        ),
        (
            "SELECT count(*) FROM audit_events WHERE event_code = ANY(:codes)",
            "Stage 15 exit or episode close-date audit history exists",
        ),
        ("SELECT count(*) FROM otp_exit_records", "OTP exit records exist"),
    )
    for query, reason in checks:
        if connection.scalar(sa.text(query), {"codes": list(NEW_EVENT_CODES)}):
            raise RuntimeError(f"Stage 15 downgrade refused: {reason}; preserve them first.")


def downgrade() -> None:
    connection = op.get_bind()
    _refuse_downgrade(connection)
    op.drop_index("ix_otp_admissions_previous", table_name=ADMISSIONS)
    op.drop_constraint(op.f("ck_otp_admissions_previous_not_self"), ADMISSIONS, type_="check")
    op.drop_constraint(
        op.f("fk_otp_admissions_previous_otp_admission_id_otp_admissions"),
        ADMISSIONS,
        type_="foreignkey",
    )
    op.drop_column(ADMISSIONS, "previous_otp_admission_id")
    for index in (
        "ix_otp_exit_records_exit_date",
        "ix_otp_exit_records_final_visit",
        "ix_otp_exit_records_category",
    ):
        op.drop_index(index, table_name=EXITS)
    op.drop_table(EXITS)
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in VALUE_IDS.values()]},
    )
    connection.execute(
        sa.text("DELETE FROM reference_sets WHERE id = CAST(:id AS UUID)"), {"id": str(SET_ID)}
    )
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"), {"id": identifier}
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
