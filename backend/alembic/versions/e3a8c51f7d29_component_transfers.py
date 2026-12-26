"""Record referral and transfer between OTP sites and stabilisation care (Annex 11 / Annex 17).

Revision ID: e3a8c51f7d29
Revises: 9d41f6b2c7e3

Adds ``component_transfers`` (OTP->SC, OTP->OTP, SC->OTP and refusals of transfer),
``component_transfer_reasons``, ``otp_admissions.inbound_transfer_id`` (the OTP admission that
received a transfer), two controlled reason sets and five permissions granted to
system_administrator only. Reasons to SC are the Annex 11 "Criteria for Transfer" (FMoH CMAM
National Operational Guidelines 2010, Annex 11, PDF p.80); reasons to OTP are the Annex 17
"Reason for Transfer to OTP" list (FMoH National Guidelines for CMAM 2016, Annex 17, PDF p.137).
Recording only: nothing here decides, suggests or evaluates a transfer. The audit category check
already allows ``cmam``, so no audit constraint changes.
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "e3a8c51f7d29"
down_revision: str | Sequence[str] | None = "9d41f6b2c7e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TRANSFERS = "component_transfers"
REASONS = "component_transfer_reasons"
ADMISSIONS = "otp_admissions"
SOURCE_2010 = "FMoH CMAM National Operational Guidelines 2010, Annex 11 (PDF p.80)"
SOURCE_2016 = "FMoH National Guidelines for CMAM 2016, Annex 17 (PDF p.137)"
# set code -> (name, description, source, ((code, label as printed), ...))
REFERENCE_SETS = {
    "ng_transfer_reason_to_inpatient": (
        "Nigerian reasons for transfer from OTP to stabilisation care",
        "Annex 11 Criteria for Transfer (FMoH 2010). Chosen by staff; never derived.",
        SOURCE_2010,
        (
            ("anorexia", "Anorexia"),
            ("acutely_ill", "Acutely Ill"),
            ("oedema", "Oedema"),
            ("no_weight_gain", "No Weight Gain"),
            ("other", "Other"),
        ),
    ),
    "ng_transfer_reason_to_outpatient": (
        "Nigerian reasons for transfer from stabilisation care to OTP",
        "Annex 17 Reason for Transfer to OTP (FMoH 2016). Chosen by staff; never derived.",
        SOURCE_2016,
        (
            ("good_appetite", "Good appetite"),
            ("no_complications", "No complications"),
            ("ready_for_recovery_phase", "Ready for recovery phase"),
            ("return_to_otp", "Return to OTP"),
            ("other", "Other"),
        ),
    ),
}
SET_IDS = {code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + code) for code in REFERENCE_SETS}
VALUE_IDS = {
    (set_code, code): uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{set_code}:{code}")
    for set_code, (_, _, _, values) in REFERENCE_SETS.items()
    for code, _ in values
}
PERMISSIONS = {
    "transfers.read": "Read transfers sent from or addressed to a site",
    "transfers.create": "Record transfers and refusals of transfer",
    "transfers.receive": "Receive transferred children at the destination",
    "transfers.record_outcome": "Record transfer outcomes at the origin",
    "transfers.correct": "Correct transfer records",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}
NEW_EVENT_CODES = (
    "CMAM.TRANSFER_RECORDED",
    "CMAM.TRANSFER_OUTCOME_RECORDED",
    "CMAM.TRANSFER_CORRECTED",
    "CMAM.TRANSFER_SLIP_VIEWED",
    "CMAM.COMPONENT_ENROLLMENT_REINSTATED",
)


def _description(label, source):
    return f"Printed as {label!r}. Source: {source}. Recording only."


def seed_reference_sets(connection):
    for set_code, (name, set_description, source, values) in REFERENCE_SETS.items():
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
        for position, (code, label) in enumerate(values, start=1):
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
        # Granted to system_administrator only, as in Stages 12-15.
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
        "component_transfers",
        sa.Column("episode_id", sa.Uuid(), nullable=False),
        sa.Column("from_component_id", sa.Uuid(), nullable=False),
        sa.Column("to_component_id", sa.Uuid(), nullable=False),
        sa.Column("source_enrollment_id", sa.Uuid(), nullable=True),
        sa.Column("parent_transfer_id", sa.Uuid(), nullable=True),
        sa.Column("origin_location_id", sa.Uuid(), nullable=True),
        sa.Column("origin_name_as_recorded", sa.String(length=200), nullable=True),
        sa.Column("destination_location_id", sa.Uuid(), nullable=True),
        sa.Column("destination_name_as_recorded", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("transfer_date", sa.Date(), nullable=False),
        sa.Column("outcome_date", sa.Date(), nullable=True),
        sa.Column("weight_kg", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column("height_length_cm", sa.Numeric(precision=7, scale=2), nullable=True),
        sa.Column("muac_mm", sa.Integer(), nullable=True),
        sa.Column("wfh_value", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column("wfh_reference_standard", sa.String(length=32), nullable=True),
        sa.Column("oedema_id", sa.Uuid(), nullable=True),
        sa.Column("appetite_test_id", sa.Uuid(), nullable=True),
        sa.Column("treatment_given_as_recorded", sa.String(length=1000), nullable=True),
        sa.Column("comments_as_recorded", sa.String(length=1000), nullable=True),
        sa.Column("transport_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("receiving_facility_called", sa.Boolean(), nullable=True),
        sa.Column("other_reason_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("refusal_reason_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("cancellation_reason_as_recorded", sa.String(length=500), nullable=True),
        sa.Column("follow_up_visit_id", sa.Uuid(), nullable=True),
        sa.Column(
            "episode_closed_by_outcome",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("outcome_recorded_by_user_id", sa.Uuid(), nullable=True),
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
            "(cancellation_reason_as_recorded IS NOT NULL) = (status = 'cancelled')",
            name=op.f("ck_component_transfers_cancellation_reason_consistent"),
        ),
        sa.CheckConstraint(
            (
                "(destination_location_id IS NULL) != (destination_name_as_recorded IS NULL) OR "
                "(status = 'refused' AND destination_location_id IS NULL AND "
                "destination_name_as_recorded IS NULL)"
            ),
            name=op.f("ck_component_transfers_destination_one"),
        ),
        sa.CheckConstraint(
            "(outcome_recorded_by_user_id IS NULL) = (status IN ('pending','refused'))",
            name=op.f("ck_component_transfers_outcome_actor_consistent"),
        ),
        sa.CheckConstraint(
            (
                "(status IN ('arrived','died_in_transit','cancelled') AND outcome_date IS NOT "
                "NULL) OR (status IN ('pending','refused') AND outcome_date IS NULL) OR status = "
                "'not_arrived'"
            ),
            name=op.f("ck_component_transfers_outcome_date_by_status"),
        ),
        sa.CheckConstraint(
            "NOT episode_closed_by_outcome OR status = 'died_in_transit'",
            name=op.f("ck_component_transfers_closed_by_outcome_only_death"),
        ),
        sa.CheckConstraint(
            (
                "height_length_cm IS NULL OR (height_length_cm >= 0 AND height_length_cm != "
                "'NaN'::numeric AND height_length_cm < 'Infinity'::numeric)"
            ),
            name=op.f("ck_component_transfers_height_length_valid"),
        ),
        sa.CheckConstraint(
            "refusal_reason_as_recorded IS NULL OR status = 'refused'",
            name=op.f("ck_component_transfers_refusal_reason_only_refused"),
        ),
        sa.CheckConstraint(
            "status IN ('pending','not_arrived','arrived','died_in_transit','cancelled','refused')",
            name=op.f("ck_component_transfers_status_valid"),
        ),
        sa.CheckConstraint(
            (
                "weight_kg IS NULL OR (weight_kg >= 0 AND weight_kg != 'NaN'::numeric AND "
                "weight_kg < 'Infinity'::numeric)"
            ),
            name=op.f("ck_component_transfers_weight_valid"),
        ),
        sa.CheckConstraint(
            (
                "wfh_reference_standard IS NULL OR wfh_reference_standard != 'nchs_percent_median' "
                "OR wfh_value >= 0"
            ),
            name=op.f("ck_component_transfers_wfh_nchs_nonnegative"),
        ),
        sa.CheckConstraint(
            (
                "wfh_reference_standard IS NULL OR wfh_reference_standard IN "
                "('who_z_score','nchs_percent_median')"
            ),
            name=op.f("ck_component_transfers_wfh_standard_valid"),
        ),
        sa.CheckConstraint(
            (
                "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric AND wfh_value < "
                "'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)"
            ),
            name=op.f("ck_component_transfers_wfh_finite"),
        ),
        sa.CheckConstraint(
            "(origin_location_id IS NULL) != (origin_name_as_recorded IS NULL)",
            name=op.f("ck_component_transfers_origin_exactly_one"),
        ),
        sa.CheckConstraint(
            "(source_enrollment_id IS NULL) != (parent_transfer_id IS NULL)",
            name=op.f("ck_component_transfers_source_or_parent"),
        ),
        sa.CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)",
            name=op.f("ck_component_transfers_wfh_pair_consistent"),
        ),
        sa.CheckConstraint(
            _bounded("cancellation_reason_as_recorded", 500),
            name=op.f("ck_component_transfers_cancellation_reason_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            _bounded("comments_as_recorded", 1000),
            name=op.f("ck_component_transfers_comments_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            _bounded("destination_name_as_recorded", 200),
            name=op.f("ck_component_transfers_destination_name_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            "muac_mm IS NULL OR muac_mm >= 0", name=op.f("ck_component_transfers_muac_nonnegative")
        ),
        sa.CheckConstraint(
            _bounded("origin_name_as_recorded", 200),
            name=op.f("ck_component_transfers_origin_name_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            _bounded("other_reason_as_recorded", 500),
            name=op.f("ck_component_transfers_other_reason_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            "outcome_date IS NULL OR outcome_date >= transfer_date",
            name=op.f("ck_component_transfers_outcome_date_ordered"),
        ),
        sa.CheckConstraint(
            "parent_transfer_id IS NULL OR parent_transfer_id != id",
            name=op.f("ck_component_transfers_parent_not_self"),
        ),
        sa.CheckConstraint(
            _bounded("refusal_reason_as_recorded", 500),
            name=op.f("ck_component_transfers_refusal_reason_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            _bounded("transport_as_recorded", 500),
            name=op.f("ck_component_transfers_transport_as_recorded_valid"),
        ),
        sa.CheckConstraint(
            _bounded("treatment_given_as_recorded", 1000),
            name=op.f("ck_component_transfers_treatment_given_as_recorded_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["appetite_test_id"],
            ["reference_values.id"],
            name=op.f("fk_component_transfers_appetite_test_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["destination_location_id"],
            ["locations.id"],
            name=op.f("fk_component_transfers_destination_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["episode_id"],
            ["cmam_episodes.id"],
            name=op.f("fk_component_transfers_episode_id_cmam_episodes"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["follow_up_visit_id"],
            ["otp_follow_up_visits.id"],
            name=op.f("fk_component_transfers_follow_up_visit_id_otp_follow_up_visits"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["from_component_id"],
            ["programme_components.id"],
            name=op.f("fk_component_transfers_from_component_id_programme_components"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["oedema_id"],
            ["reference_values.id"],
            name=op.f("fk_component_transfers_oedema_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["origin_location_id"],
            ["locations.id"],
            name=op.f("fk_component_transfers_origin_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["outcome_recorded_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_component_transfers_outcome_recorded_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parent_transfer_id"],
            ["component_transfers.id"],
            name=op.f("fk_component_transfers_parent_transfer_id_component_transfers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_component_transfers_recorded_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_enrollment_id"],
            ["component_enrollments.id"],
            name=op.f("fk_component_transfers_source_enrollment_id_component_enrollments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["to_component_id"],
            ["programme_components.id"],
            name=op.f("fk_component_transfers_to_component_id_programme_components"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_component_transfers")),
    )
    op.create_index(
        "ix_component_transfers_destination",
        "component_transfers",
        ["destination_location_id", "transfer_date", "id"],
        unique=False,
    )
    op.create_index(
        "ix_component_transfers_episode",
        "component_transfers",
        ["episode_id", "transfer_date", "id"],
        unique=False,
    )
    op.create_index(
        "ix_component_transfers_origin",
        "component_transfers",
        ["origin_location_id", "transfer_date", "id"],
        unique=False,
    )
    op.create_index(
        "ix_component_transfers_parent", "component_transfers", ["parent_transfer_id"], unique=False
    )
    op.create_index(
        "ix_component_transfers_source_enrollment",
        "component_transfers",
        ["source_enrollment_id"],
        unique=False,
    )
    op.create_index(
        "ix_component_transfers_status",
        "component_transfers",
        ["status", "transfer_date"],
        unique=False,
    )
    op.create_index(
        "uq_component_transfers_episode_unresolved",
        "component_transfers",
        ["episode_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','not_arrived')"),
    )
    op.create_index(
        "uq_component_transfers_parent_onward",
        "component_transfers",
        ["parent_transfer_id"],
        unique=True,
        postgresql_where=sa.text("parent_transfer_id IS NOT NULL AND status != 'cancelled'"),
    )
    op.create_index(
        "uq_component_transfers_source_enrollment_active",
        "component_transfers",
        ["source_enrollment_id"],
        unique=True,
        postgresql_where=sa.text(
            "source_enrollment_id IS NOT NULL AND status NOT IN ('cancelled','refused')"
        ),
    )
    op.create_table(
        "component_transfer_reasons",
        sa.Column("transfer_id", sa.Uuid(), nullable=False),
        sa.Column("reason_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["reason_id"],
            ["reference_values.id"],
            name=op.f("fk_component_transfer_reasons_reason_id_reference_values"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["transfer_id"],
            ["component_transfers.id"],
            name=op.f("fk_component_transfer_reasons_transfer_id_component_transfers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_component_transfer_reasons")),
        sa.UniqueConstraint(
            "transfer_id", "reason_id", name=op.f("uq_component_transfer_reasons_transfer_id")
        ),
    )
    op.create_index(
        "ix_component_transfer_reasons_reason",
        "component_transfer_reasons",
        ["reason_id"],
        unique=False,
    )
    op.add_column("otp_admissions", sa.Column("inbound_transfer_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_otp_admissions_inbound_transfer_id"), "otp_admissions", ["inbound_transfer_id"]
    )
    op.create_foreign_key(
        op.f("fk_otp_admissions_inbound_transfer_id_component_transfers"),
        "otp_admissions",
        "component_transfers",
        ["inbound_transfer_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    connection = op.get_bind()
    seed_reference_sets(connection)
    seed_permissions(connection)


def _refuse_downgrade(connection):
    # Most specific first, so each reason is reported (and testable) on its own. Ids only.
    checks = (
        (
            "SELECT count(*) FROM otp_admissions WHERE inbound_transfer_id IS NOT NULL",
            "OTP admissions that received a transfer exist",
        ),
        (
            "SELECT count(*) FROM component_transfers WHERE episode_closed_by_outcome",
            "CMAM Episodes closed by a transfer outcome exist",
        ),
        (
            "SELECT count(*) FROM audit_events WHERE event_code = ANY(:codes)",
            "Stage 16 transfer or reinstatement audit history exists",
        ),
        ("SELECT count(*) FROM component_transfers", "transfer records exist"),
    )
    for query, reason in checks:
        if connection.scalar(sa.text(query), {"codes": list(NEW_EVENT_CODES)}):
            raise RuntimeError(f"Stage 16 downgrade refused: {reason}; preserve them first.")


def downgrade() -> None:
    connection = op.get_bind()
    _refuse_downgrade(connection)
    op.drop_constraint(
        op.f("fk_otp_admissions_inbound_transfer_id_component_transfers"),
        ADMISSIONS,
        type_="foreignkey",
    )
    op.drop_constraint(op.f("uq_otp_admissions_inbound_transfer_id"), ADMISSIONS, type_="unique")
    op.drop_column(ADMISSIONS, "inbound_transfer_id")
    op.drop_index("ix_component_transfer_reasons_reason", table_name=REASONS)
    op.drop_table(REASONS)
    for index in (
        "uq_component_transfers_source_enrollment_active",
        "uq_component_transfers_parent_onward",
        "uq_component_transfers_episode_unresolved",
        "ix_component_transfers_status",
        "ix_component_transfers_source_enrollment",
        "ix_component_transfers_parent",
        "ix_component_transfers_origin",
        "ix_component_transfers_episode",
        "ix_component_transfers_destination",
    ):
        op.drop_index(index, table_name=TRANSFERS)
    op.drop_table(TRANSFERS)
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
