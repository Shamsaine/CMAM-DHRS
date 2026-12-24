"""Remove the Ethiopian OTP card (legacy form version) from the system (decision D6).

Revision ID: 7c3e5d19a2b8
Revises: 5e7c2a91d4f3

Stage 14 kept ``et_otp_treatment_followup_card`` as a frozen legacy form version. MO decided on
2026-12-20 (decision register D6) to remove it completely: the system is built only for Nigeria
and no deployed record depends on it. This forward migration narrows ``form_version`` to the
Nigerian card, drops the Ethiopian-only columns and deletes the six Ethiopian-only reference sets.
Earlier migrations are unchanged.

The upgrade never deletes or converts patient data: it refuses, listing row ids only, while any
legacy-version admission, any reference to a removed value or any value in a removed column
exists. It writes no audit events.

The downgrade restores the structure and the controlled seeds exactly as they were at
5e7c2a91d4f3 (the same uuid5 ids, reusing the earlier migrations' conflict-checked seeders). It
cannot restore data: the restored columns are empty.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa

from alembic import op

revision: str = "7c3e5d19a2b8"
down_revision: str | Sequence[str] | None = "5e7c2a91d4f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY = "et_otp_treatment_followup_card"
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
ADMISSIONS = "otp_admissions"
VISITS = "otp_follow_up_visits"
# Ethiopian-only columns (Stage 14 mapping, "Ethiopian-card fields with no Nigerian equivalent")
# plus the verbatim WFH text, which the Nigerian card records as a number (wfh_value).
ADMISSION_LEGACY_COLUMNS = (
    "referrer_name",
    "admission_type_id",
    "admission_route_id",
    "readmission_relapse",
    "additional_information",
    "admission_criterion_other",
    "wfh_as_recorded",
)
VISIT_LEGACY_COLUMNS = (
    "week_number",
    "anaemia_palmar_pallor_as_recorded",
    "skin_infection",
    "action_needed",
    "other_medication",
    "wfh_as_recorded",
)
# Reference columns shared by both cards: their Ethiopian values are removed with the sets.
SHARED_REFERENCE_COLUMNS = {
    ADMISSIONS: ("referral_source_id", "bilateral_pitting_oedema_id"),
    VISITS: ("bilateral_pitting_oedema_id", "rutf_test_id", "visit_outcome_id"),
}


def _earlier(revision_id):
    """Load an earlier migration module (read-only) to reuse its controlled seed definitions."""
    path = next((Path(__file__).parent).glob(revision_id + "_*.py"))
    spec = importlib.util.spec_from_file_location(f"cmam_migration_{revision_id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _legacy_seed_modules():
    # d4229f3cb64a (Stage 12): admission type/route, referral source, oedema grades.
    # b587906074b5 (Stage 13): RUTF test passed/failed, Ethiopian visit outcome legend.
    return _earlier("d4229f3cb64a"), _earlier("b587906074b5")


def _legacy_ids():
    set_ids, value_ids = [], []
    for module in _legacy_seed_modules():
        set_ids += [str(value) for value in module.SET_IDS.values()]
        value_ids += [str(value) for value in module.VALUE_IDS.values()]
    return set_ids, value_ids


def _ids(connection, query, params=None):
    return [str(row[0]) for row in connection.execute(sa.text(query), params or {})]


def _refuse(reason, ids):
    listed = ", ".join(sorted(ids)[:50])
    more = f" (and {len(ids) - 50} more)" if len(ids) > 50 else ""
    raise RuntimeError(
        f"Stage 15 Part A upgrade refused: {reason}. Row ids: {listed}{more}. "
        "Resolve them first; patient data is never deleted or converted."
    )


def _check_preconditions(connection, value_ids):
    legacy = _ids(
        connection,
        "SELECT id FROM otp_admissions WHERE form_version = :legacy ORDER BY id",
        {"legacy": LEGACY},
    )
    if legacy:
        _refuse("OTP admissions captured on the Ethiopian card exist", legacy)
    for table, columns in ((ADMISSIONS, ADMISSION_LEGACY_COLUMNS), (VISITS, VISIT_LEGACY_COLUMNS)):
        condition = " OR ".join(f"{column} IS NOT NULL" for column in columns)
        rows = _ids(connection, f"SELECT id FROM {table} WHERE {condition} ORDER BY id")  # noqa: S608
        if rows:
            _refuse(f"{table} rows hold values in Ethiopian-only columns", rows)
    for table, columns in SHARED_REFERENCE_COLUMNS.items():
        condition = " OR ".join(f"{column} = ANY(CAST(:ids AS UUID[]))" for column in columns)
        rows = _ids(
            connection,
            f"SELECT id FROM {table} WHERE {condition} ORDER BY id",  # noqa: S608
            {"ids": value_ids},
        )
        if rows:
            _refuse(f"{table} rows reference Ethiopian-card reference values", rows)


def upgrade() -> None:
    connection = op.get_bind()
    set_ids, value_ids = _legacy_ids()
    _check_preconditions(connection, value_ids)

    # Form version: the mechanism stays (a revised Nigerian card or the future TSFP card can add
    # a version); only the Nigerian card is valid now. There is no server default to change.
    op.drop_constraint(op.f("ck_otp_admissions_form_version_valid"), ADMISSIONS, type_="check")
    op.create_check_constraint("form_version_valid", ADMISSIONS, f"form_version IN ('{NIGERIAN}')")

    op.drop_index("ix_otp_admissions_admission_type", table_name=ADMISSIONS)
    op.drop_index("ix_otp_admissions_admission_route", table_name=ADMISSIONS)
    for column in ("admission_type_id", "admission_route_id"):
        op.drop_constraint(
            op.f(f"fk_otp_admissions_{column}_reference_values"), ADMISSIONS, type_="foreignkey"
        )
    for name in (
        "referrer_name_nonblank",
        "additional_information_valid",
        "wfh_as_recorded_nonblank",
        "criterion_other_nonblank",
    ):
        op.drop_constraint(op.f(f"ck_otp_admissions_{name}"), ADMISSIONS, type_="check")
    for column in ADMISSION_LEGACY_COLUMNS:
        op.drop_column(ADMISSIONS, column)

    for name in (
        "week_nonnegative",
        "wfh_as_recorded_nonblank",
        "anaemia_pallor_nonblank",
        "other_medication_valid",
    ):
        op.drop_constraint(op.f(f"ck_otp_follow_up_visits_{name}"), VISITS, type_="check")
    for column in VISIT_LEGACY_COLUMNS:
        op.drop_column(VISITS, column)

    # Delete the Ethiopian-only value lists (no row references them; checked above).
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": value_ids},
    )
    connection.execute(
        sa.text("DELETE FROM reference_sets WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": set_ids},
    )


def downgrade() -> None:
    connection = op.get_bind()
    # Structure only: the restored columns are nullable and empty; no data is reconstructed.
    for module in _legacy_seed_modules():
        module.seed_reference_sets(connection)

    op.add_column(VISITS, sa.Column("week_number", sa.Integer(), nullable=True))
    op.add_column(VISITS, sa.Column("wfh_as_recorded", sa.String(50), nullable=True))
    op.add_column(
        VISITS, sa.Column("anaemia_palmar_pallor_as_recorded", sa.String(50), nullable=True)
    )
    op.add_column(VISITS, sa.Column("skin_infection", sa.Boolean(), nullable=True))
    op.add_column(VISITS, sa.Column("action_needed", sa.Boolean(), nullable=True))
    op.add_column(VISITS, sa.Column("other_medication", sa.Text(), nullable=True))
    op.create_check_constraint(
        "week_nonnegative", VISITS, "week_number IS NULL OR week_number >= 0"
    )
    op.create_check_constraint(
        "wfh_as_recorded_nonblank",
        VISITS,
        "wfh_as_recorded IS NULL OR length(btrim(wfh_as_recorded)) > 0",
    )
    op.create_check_constraint(
        "anaemia_pallor_nonblank",
        VISITS,
        "anaemia_palmar_pallor_as_recorded IS NULL "
        "OR length(btrim(anaemia_palmar_pallor_as_recorded)) > 0",
    )
    op.create_check_constraint(
        "other_medication_valid",
        VISITS,
        "other_medication IS NULL OR (length(btrim(other_medication)) > 0 "
        "AND length(other_medication) <= 500)",
    )

    op.add_column(ADMISSIONS, sa.Column("referrer_name", sa.String(200), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("admission_type_id", sa.Uuid(), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("admission_route_id", sa.Uuid(), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("readmission_relapse", sa.Boolean(), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("additional_information", sa.Text(), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("wfh_as_recorded", sa.String(50), nullable=True))
    op.add_column(ADMISSIONS, sa.Column("admission_criterion_other", sa.String(200), nullable=True))
    op.create_check_constraint(
        "referrer_name_nonblank",
        ADMISSIONS,
        "referrer_name IS NULL OR length(btrim(referrer_name)) > 0",
    )
    op.create_check_constraint(
        "additional_information_valid",
        ADMISSIONS,
        "additional_information IS NULL OR (length(btrim(additional_information)) > 0 "
        "AND length(additional_information) <= 2000)",
    )
    op.create_check_constraint(
        "wfh_as_recorded_nonblank",
        ADMISSIONS,
        "wfh_as_recorded IS NULL OR length(btrim(wfh_as_recorded)) > 0",
    )
    op.create_check_constraint(
        "criterion_other_nonblank",
        ADMISSIONS,
        "admission_criterion_other IS NULL OR length(btrim(admission_criterion_other)) > 0",
    )
    for column in ("admission_type_id", "admission_route_id"):
        op.create_foreign_key(
            op.f(f"fk_otp_admissions_{column}_reference_values"),
            ADMISSIONS,
            "reference_values",
            [column],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_otp_admissions_admission_type", ADMISSIONS, ["admission_type_id"])
    op.create_index("ix_otp_admissions_admission_route", ADMISSIONS, ["admission_route_id"])

    op.drop_constraint(op.f("ck_otp_admissions_form_version_valid"), ADMISSIONS, type_="check")
    op.create_check_constraint(
        "form_version_valid", ADMISSIONS, f"form_version IN ('{LEGACY}', '{NIGERIAN}')"
    )
