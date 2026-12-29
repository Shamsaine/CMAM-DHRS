"""Record absences, home visits and defaulter follow-up (Stage 17).

Revision ID: b6d2e8f4a913
Revises: e3a8c51f7d29

Adds ``otp_home_visits`` with its two reason link tables, ``otp_exit_follow_up_reports`` (a
death reported later for an unconfirmed defaulter, 2016 7.1 p.80), the column
``otp_exit_records.defaulter_confirmed_on`` (2016 "Defaulter-Confirmed") and the server-set
marker ``component_transfers.death_recorded_after_closure`` (a death in transit recorded after a
manual closure, decision register P29). Seeds two controlled reason sets and three permissions
granted to system_administrator only. Reasons for a home visit are the 2010 "Follow up
activities" list (FMoH CMAM National Operational Guidelines 2010, p.29 [PDF p.20]) plus the
Table 4.13 refusal of stabilisation care (p.45 [36]); reasons for not attending are the ten
factors of p.48 [39], in printed order. Recording only: nothing here records an absence, marks a
child, requests a visit or creates an exit. The audit category check already allows ``otp``.
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "b6d2e8f4a913"
down_revision: str | Sequence[str] | None = "e3a8c51f7d29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HOME_VISITS = "otp_home_visits"
REASONS = "otp_home_visit_reasons"
ABSENCE_REASONS = "otp_home_visit_absence_reasons"
REPORTS = "otp_exit_follow_up_reports"
SOURCE_P29 = "FMoH CMAM National Operational Guidelines 2010, Follow up activities, p.29 [PDF p.20]"
SOURCE_T413 = "FMoH CMAM National Operational Guidelines 2010, Table 4.13, p.45 [PDF p.36]"
SOURCE_P48 = (
    "FMoH CMAM National Operational Guidelines 2010, Children who are Absentees and Defaulters, "
    "p.48 [PDF p.39]"
)
# set code -> (name, description, ((code, label as printed, source), ...))
REFERENCE_SETS = {
    "ng_home_visit_reason": (
        "Nigerian reasons for an OTP home follow-up",
        "2010 Follow up activities (p.29) and Table 4.13. Chosen by staff; never derived.",
        (
            ("absenteeism", "Absenteeism", SOURCE_P29),
            ("defaulting", "Defaulting", SOURCE_P29),
            ("death", "Death", SOURCE_P29),
            ("missing_patient", "Missing patients", SOURCE_P29),
            (
                "recent_transfer",
                "Children recently transferred from stabilisation care to OTP or vice versa",
                SOURCE_P29,
            ),
            (
                "not_progressing",
                "Children not progressing as expected during treatment in OTP",
                SOURCE_P29,
            ),
            (
                "refused_stabilisation_care",
                "Family refuses Stabilisation care despite health worker’s advice",
                SOURCE_T413,
            ),
        ),
    ),
    "ng_non_attendance_reason": (
        "Nigerian factors related to defaulting from OTP",
        "2010 p.48 factors related to defaulting, in printed order. Found at a home visit; "
        "chosen by staff; never derived.",
        (
            ("clinic_schedule", "Clinic schedules making OTP service inaccessible", SOURCE_P48),
            ("staff_attitude", "Poor attitude of health care staff", SOURCE_P48),
            ("lack_of_understanding", "Lack of understanding by caregiver", SOURCE_P48),
            (
                "cultural_barriers",
                "Cultural barriers (e.g. male permission / male relative needed to attend OTP)",
                SOURCE_P48,
            ),
            ("migration", "Migration to another location", SOURCE_P48),
            ("death_of_child", "Death of the child", SOURCE_P48),
            ("physical_or_climatic_barriers", "Physical or climatic barriers", SOURCE_P48),
            ("harvesting_or_planting_season", "Harvesting / planting season", SOURCE_P48),
            ("distance", "Distance", SOURCE_P48),
            ("cost_of_transport", "Cost of transport", SOURCE_P48),
        ),
    ),
}
SET_IDS = {code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + code) for code in REFERENCE_SETS}
VALUE_IDS = {
    (set_code, code): uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{set_code}:{code}")
    for set_code, (_, _, values) in REFERENCE_SETS.items()
    for code, _, _ in values
}
PERMISSIONS = {
    "otp.home_visits.read": "Read OTP home visits",
    "otp.home_visits.create": "Request OTP home visits and record their result or cancellation",
    "otp.home_visits.correct": "Correct OTP home visits",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
NEW_EVENT_CODES = (
    "OTP.HOME_VISIT_RECORDED",
    "OTP.HOME_VISIT_UPDATED",
    "OTP.HOME_VISIT_CORRECTED",
    "OTP.EXIT_FOLLOW_UP_RECORDED",
    "OTP.EXIT_FOLLOW_UP_CORRECTED",
    "OTP.EXIT_FOLLOW_UP_WITHDRAWN",
)
HOME_VISIT_TEXT_LIMITS = {
    "request_note_as_recorded": 1000,
    "assigned_to_name_as_recorded": 200,
    "visited_by_name_as_recorded": 200,
    "findings_as_recorded": 1000,
    "agreed_plan_as_recorded": 1000,
    "cancellation_reason_as_recorded": 500,
}


def _description(label, source):
    return f"Printed as {label!r}. Source: {source}. Recording only."


def seed_reference_sets(connection):
    for set_code, (name, set_description, values) in REFERENCE_SETS.items():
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
            "description": set_description,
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
            {"id": str(set_id), "code": set_code, "name": name, "description": set_description},
        )
        for position, (code, label, source) in enumerate(values, start=1):
            identifier = VALUE_IDS[(set_code, code)]
            description = _description(label, source)
            sort_order = position * 10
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
            raise RuntimeError(f"The controlled permission {code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        # Granted to system_administrator only, as in Stages 12-16.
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


def _reason_link(table):
    op.create_table(
        table,
        sa.Column("home_visit_id", sa.Uuid(), nullable=False),
        sa.Column("reason_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["home_visit_id"],
            ["otp_home_visits.id"],
            name=op.f(f"fk_{table}_home_visit_id_otp_home_visits"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reason_id"],
            ["reference_values.id"],
            name=op.f(f"fk_{table}_reason_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("home_visit_id", "reason_id", name=op.f(f"uq_{table}_home_visit_id")),
    )
    op.create_index(f"ix_{table}_reason", table, ["reason_id"], unique=False)


def upgrade() -> None:
    op.add_column(
        "component_transfers",
        sa.Column(
            "death_recorded_after_closure",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_component_transfers_death_after_closure_consistent"),
        "component_transfers",
        "NOT death_recorded_after_closure OR "
        "(status = 'died_in_transit' AND NOT episode_closed_by_outcome)",
    )
    op.add_column("otp_exit_records", sa.Column("defaulter_confirmed_on", sa.Date(), nullable=True))

    op.create_table(
        HOME_VISITS,
        sa.Column("otp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("component_transfer_id", sa.Uuid(), nullable=True),
        sa.Column("otp_follow_up_visit_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("requested_on", sa.Date(), nullable=False),
        sa.Column("request_note_as_recorded", sa.String(length=1000), nullable=True),
        sa.Column("assigned_to_name_as_recorded", sa.String(length=200), nullable=True),
        sa.Column("visited_on", sa.Date(), nullable=True),
        sa.Column("visited_by_name_as_recorded", sa.String(length=200), nullable=True),
        sa.Column("child_status", sa.String(length=16), nullable=True),
        sa.Column("findings_as_recorded", sa.String(length=1000), nullable=True),
        sa.Column("agreed_plan_as_recorded", sa.String(length=1000), nullable=True),
        sa.Column("cancelled_on", sa.Date(), nullable=True),
        sa.Column("cancellation_reason_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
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
            "status IN ('requested','completed','cancelled')",
            name=op.f("ck_otp_home_visits_status_valid"),
        ),
        sa.CheckConstraint(
            "child_status IS NULL OR child_status IN ('alive','died','not_known')",
            name=op.f("ck_otp_home_visits_child_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (visited_on IS NOT NULL) "
            "AND (status = 'completed') = (visited_by_name_as_recorded IS NOT NULL) "
            "AND (status = 'completed') = (child_status IS NOT NULL)",
            name=op.f("ck_otp_home_visits_completed_fields_consistent"),
        ),
        sa.CheckConstraint(
            "status = 'completed' OR "
            "(findings_as_recorded IS NULL AND agreed_plan_as_recorded IS NULL)",
            name=op.f("ck_otp_home_visits_result_text_only_completed"),
        ),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_on IS NOT NULL) "
            "AND (status = 'cancelled') = (cancellation_reason_as_recorded IS NOT NULL)",
            name=op.f("ck_otp_home_visits_cancelled_fields_consistent"),
        ),
        sa.CheckConstraint(
            "(status = 'requested') = (closed_by_user_id IS NULL)",
            name=op.f("ck_otp_home_visits_closed_by_consistent"),
        ),
        sa.CheckConstraint(
            "visited_on IS NULL OR visited_on >= requested_on",
            name=op.f("ck_otp_home_visits_visited_on_ordered"),
        ),
        sa.CheckConstraint(
            "cancelled_on IS NULL OR cancelled_on >= requested_on",
            name=op.f("ck_otp_home_visits_cancelled_on_ordered"),
        ),
        *(
            sa.CheckConstraint(
                _bounded(column, limit), name=op.f(f"ck_otp_home_visits_{column}_valid")
            )
            for column, limit in HOME_VISIT_TEXT_LIMITS.items()
        ),
        sa.ForeignKeyConstraint(
            ["otp_admission_id"],
            ["otp_admissions.id"],
            name=op.f("fk_otp_home_visits_otp_admission_id_otp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["component_transfer_id"],
            ["component_transfers.id"],
            name=op.f("fk_otp_home_visits_component_transfer_id_component_transfers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["otp_follow_up_visit_id"],
            ["otp_follow_up_visits.id"],
            name=op.f("fk_otp_home_visits_otp_follow_up_visit_id_otp_follow_up_visits"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_otp_home_visits_requested_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_otp_home_visits_closed_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_home_visits")),
    )
    op.create_index(
        "uq_otp_home_visits_admission_requested",
        HOME_VISITS,
        ["otp_admission_id"],
        unique=True,
        postgresql_where=sa.text("status = 'requested'"),
    )
    op.create_index(
        "ix_otp_home_visits_admission",
        HOME_VISITS,
        ["otp_admission_id", "requested_on", "id"],
        unique=False,
    )
    op.create_index(
        "ix_otp_home_visits_status", HOME_VISITS, ["status", "requested_on"], unique=False
    )
    op.create_index(
        "ix_otp_home_visits_transfer", HOME_VISITS, ["component_transfer_id"], unique=False
    )
    op.create_index(
        "ix_otp_home_visits_visit", HOME_VISITS, ["otp_follow_up_visit_id"], unique=False
    )
    _reason_link(REASONS)
    _reason_link(ABSENCE_REASONS)

    op.create_table(
        REPORTS,
        sa.Column("otp_exit_record_id", sa.Uuid(), nullable=False),
        sa.Column("learned_on", sa.Date(), nullable=False),
        sa.Column("died_on", sa.Date(), nullable=True),
        sa.Column("cause_of_death_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("otp_home_visit_id", sa.Uuid(), nullable=True),
        sa.Column("withdrawn_on", sa.Date(), nullable=True),
        sa.Column("withdrawn_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("withdrawal_reason_as_recorded", sa.String(length=500), nullable=True),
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
            "died_on IS NULL OR died_on <= learned_on",
            name=op.f("ck_otp_exit_follow_up_reports_died_on_ordered"),
        ),
        sa.CheckConstraint(
            "(withdrawn_on IS NULL) = (withdrawn_by_user_id IS NULL) "
            "AND (withdrawn_on IS NULL) = (withdrawal_reason_as_recorded IS NULL)",
            name=op.f("ck_otp_exit_follow_up_reports_withdrawal_consistent"),
        ),
        sa.CheckConstraint(
            _bounded("cause_of_death_as_recorded", 500),
            name=op.f("ck_otp_exit_follow_up_reports_cause_of_death_valid"),
        ),
        sa.CheckConstraint(
            _bounded("withdrawal_reason_as_recorded", 500),
            name=op.f("ck_otp_exit_follow_up_reports_withdrawal_reason_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["otp_exit_record_id"],
            ["otp_exit_records.id"],
            name=op.f("fk_otp_exit_follow_up_reports_otp_exit_record_id_otp_exit_records"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["otp_home_visit_id"],
            ["otp_home_visits.id"],
            name=op.f("fk_otp_exit_follow_up_reports_otp_home_visit_id_otp_home_visits"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["withdrawn_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_otp_exit_follow_up_reports_withdrawn_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_otp_exit_follow_up_reports_recorded_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_exit_follow_up_reports")),
    )
    op.create_index(
        "uq_otp_exit_follow_up_reports_exit_active",
        REPORTS,
        ["otp_exit_record_id"],
        unique=True,
        postgresql_where=sa.text("withdrawn_on IS NULL"),
    )
    op.create_index(
        "ix_otp_exit_follow_up_reports_exit",
        REPORTS,
        ["otp_exit_record_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_otp_exit_follow_up_reports_home_visit", REPORTS, ["otp_home_visit_id"], unique=False
    )

    connection = op.get_bind()
    seed_reference_sets(connection)
    seed_permissions(connection)


def _refuse_downgrade(connection):
    # Most specific first, so each reason is reported (and testable) on its own. Kinds only.
    checks = (
        ("SELECT count(*) FROM otp_exit_follow_up_reports", "death reports exist"),
        ("SELECT count(*) FROM otp_home_visits", "home visits exist"),
        (
            "SELECT count(*) FROM otp_exit_records WHERE defaulter_confirmed_on IS NOT NULL",
            "defaulter confirmation dates exist",
        ),
        (
            "SELECT count(*) FROM component_transfers WHERE death_recorded_after_closure",
            "deaths in transit recorded after a manual Episode closure exist",
        ),
        (
            "SELECT count(*) FROM otp_exit_records e "
            "JOIN reference_values c ON c.id = e.exit_category_id AND c.code = 'died' "
            "WHERE e.exit_date < (SELECT max(v.visit_date) FROM otp_follow_up_visits v "
            "WHERE v.otp_admission_id = e.otp_admission_id)",
            "died exits dated before recorded absences exist",
        ),
        (
            "SELECT count(*) FROM audit_events WHERE event_code = ANY(:codes)",
            "Stage 17 home visit or exit follow-up audit history exists",
        ),
    )
    for query, reason in checks:
        if connection.scalar(sa.text(query), {"codes": list(NEW_EVENT_CODES)}):
            raise RuntimeError(f"Stage 17 downgrade refused: {reason}; preserve them first.")


def downgrade() -> None:
    connection = op.get_bind()
    _refuse_downgrade(connection)
    for index in (
        "ix_otp_exit_follow_up_reports_home_visit",
        "ix_otp_exit_follow_up_reports_exit",
        "uq_otp_exit_follow_up_reports_exit_active",
    ):
        op.drop_index(index, table_name=REPORTS)
    op.drop_table(REPORTS)
    for table in (ABSENCE_REASONS, REASONS):
        op.drop_index(f"ix_{table}_reason", table_name=table)
        op.drop_table(table)
    for index in (
        "ix_otp_home_visits_visit",
        "ix_otp_home_visits_transfer",
        "ix_otp_home_visits_status",
        "ix_otp_home_visits_admission",
        "uq_otp_home_visits_admission_requested",
    ):
        op.drop_index(index, table_name=HOME_VISITS)
    op.drop_table(HOME_VISITS)
    op.drop_column("otp_exit_records", "defaulter_confirmed_on")
    op.drop_constraint(
        op.f("ck_component_transfers_death_after_closure_consistent"),
        "component_transfers",
        type_="check",
    )
    op.drop_column("component_transfers", "death_recorded_after_closure")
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
