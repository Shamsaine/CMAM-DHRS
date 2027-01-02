"""Stage 14 migration: legacy backfill, exact MUAC conversion, seeds and safe downgrade.

Stage 15 (D6) removed the earlier card from the application, so pre-Stage 14 records can no longer
be created through the API. They are made by creating a minimal admission at head, downgrading
to the Stage 14 revision and relabelling the row there (raw SQL: the current models describe the
head schema, not this one).
"""

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select, text, update
from test_otp_admissions import HEAD, OTP, PRE_D6, allow_otp, minimal_body, relabel_admissions
from test_otp_nigerian import NG_ALL
from test_sfp import patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.clinical_rules.models import ClinicalRuleSet, ClinicalRuleValue
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
STAGE14 = PRE_D6
PREVIOUS = "b587906074b5"


def stage14_migration():
    path = next(Path("alembic/versions").glob(STAGE14 + "_*.py"))
    spec = importlib.util.spec_from_file_location("stage14_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def head_admission(world, name, muac_mm, dob):
    """A minimal admission and visit created at head, before any downgrade."""
    child = await patient(world, name=name, dob=dob)
    response = await world.env.client.post(
        OTP, headers=world.worker_headers, json=minimal_body(world, child["id"], muac_mm=muac_mm)
    )
    assert response.status_code == 201, response.text
    admission = response.json()
    visit = await world.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=world.worker_headers,
        json={"visit_date": "2025-03-10", "muac_mm": muac_mm + 2},
    )
    assert visit.status_code == 201, visit.text
    return admission, visit.json()


async def to_stage14_as_legacy(world):
    """Downgrade to the Stage 14 schema and mark every admission as a pre-Stage 14 record."""
    await world.env.migrate(STAGE14, downgrade=True)
    await relabel_admissions(world, legacy=True)


async def test_upgrade_backfills_legacy_version_and_converts_muac_exactly(world):
    w = world
    await allow_otp(w, permissions=NG_ALL, code="migration_worker")
    first, first_visit = await head_admission(w, "Amina Okafor", 115, "2021-01-05")
    second, _ = await head_admission(w, "Bello Musa", 120, "2022-06-10")
    async with w.env.database.session_factory() as db, db.begin():
        audit_before = await db.scalar(select(func.count()).select_from(AuditEvent))

    await to_stage14_as_legacy(w)
    await w.env.migrate(PREVIOUS, downgrade=True)
    assert await version(w) == PREVIOUS
    async with w.env.database.session_factory() as db, db.begin():
        rows = dict((await db.execute(text("SELECT id, muac_cm FROM otp_admissions"))).all())
        assert {str(k): str(v) for k, v in rows.items()} == {
            first["id"]: "11.50",
            second["id"]: "12.00",
        }
        assert not await db.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name LIKE 'otp\\_%' "
                "AND column_name IN ('form_version', 'muac_mm', 'entry_category_id')"
            )
        )
        assert not await db.scalar(text("SELECT to_regclass('clinical_rule_sets')"))
        # A fractional millimetre cannot be converted exactly.
        await db.execute(
            text("UPDATE otp_admissions SET muac_cm = 11.55 WHERE id = CAST(:id AS UUID)"),
            {"id": second["id"]},
        )
        await db.execute(
            text("UPDATE otp_follow_up_visits SET muac_cm = 11.71 WHERE id = CAST(:id AS UUID)"),
            {"id": first_visit["id"]},
        )
    with pytest.raises(RuntimeError, match="not whole millimetres") as failure:
        await w.env.migrate(STAGE14)
    assert second["id"] in str(failure.value) and "11.55" not in str(failure.value)
    assert await version(w) == PREVIOUS
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            text("UPDATE otp_admissions SET muac_cm = 11.6 WHERE id = CAST(:id AS UUID)"),
            {"id": second["id"]},
        )
    with pytest.raises(RuntimeError, match="otp_follow_up_visits rows") as failure:
        await w.env.migrate(STAGE14)
    assert first_visit["id"] in str(failure.value)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            text("UPDATE otp_follow_up_visits SET muac_cm = 11.7 WHERE id = CAST(:id AS UUID)"),
            {"id": first_visit["id"]},
        )

    await w.env.migrate(STAGE14)
    assert await version(w) == STAGE14
    legacy = stage14_migration().LEGACY
    async with w.env.database.session_factory() as db, db.begin():
        rows = await db.execute(text("SELECT id, form_version, muac_mm FROM otp_admissions"))
        assert {str(row.id): (row.form_version, row.muac_mm) for row in rows} == {
            first["id"]: (legacy, 115),
            second["id"]: (legacy, 116),
        }
        assert (
            await db.scalar(
                text("SELECT muac_mm FROM otp_follow_up_visits WHERE id = CAST(:id AS UUID)"),
                {"id": first_visit["id"]},
            )
            == 117
        )
        # The unit conversion writes no audit events.
        assert await db.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
    # Stage 15 (D6): such records must be relabelled before the Part A upgrade accepts them.
    await relabel_admissions(w, legacy=False)
    await w.env.migrate()
    assert await version(w) == HEAD
    restored = await w.env.client.get(f"{OTP}/{first['id']}", headers=w.worker_headers)
    assert restored.json()["muac_mm"] == 115


async def set_muac(world, admission_id, muac_mm):
    async with world.env.database.session_factory() as db, db.begin():
        await db.execute(
            text("UPDATE otp_admissions SET muac_mm = :muac WHERE id = CAST(:id AS UUID)"),
            {"muac": muac_mm, "id": admission_id},
        )


async def test_downgrade_refuses_when_stage14_data_exists(world):
    w = world
    await allow_otp(w, permissions=NG_ALL, code="refusal_worker")
    legacy, _ = await head_admission(w, "Chidi Eze", 118, "2021-09-15")
    await to_stage14_as_legacy(w)

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 14 downgrade refused: " + reason):
            await w.env.migrate(PREVIOUS, downgrade=True)
        assert await version(w) == STAGE14

    await set_muac(w, legacy["id"], 10000)
    await refused("MUAC values exceed")
    await set_muac(w, legacy["id"], 118)

    async with w.env.database.session_factory() as db, db.begin():
        value = await db.scalar(select(ClinicalRuleValue).limit(1))
        original_notes = value.notes
        value.notes = "Edited outside the API"
    await refused("the seeded clinical rule set was changed")
    async with w.env.database.session_factory() as db, db.begin():
        value = await db.get(ClinicalRuleValue, value.id)
        value.notes = original_notes

    async with w.env.database.session_factory() as db, db.begin():
        db.add(
            ClinicalRuleSet(
                code="local_draft",
                family_code="local",
                name="Local draft",
                status="draft",
                effective_from=date(2027, 1, 1),
            )
        )
    await refused("clinical rule sets other than the Stage 14 seed exist")
    async with w.env.database.session_factory() as db, db.begin():
        draft = await db.scalar(
            select(ClinicalRuleSet).where(ClinicalRuleSet.code == "local_draft")
        )
        await db.delete(draft)

    await relabel_admissions(w, legacy=False)
    await refused("Nigerian-card OTP admissions exist")
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
    await w.env.migrate()
    assert await version(w) == HEAD


async def test_seeds_are_idempotent_conflict_refusing_and_admin_only(world):
    w = world
    migration = stage14_migration()
    assert (migration.revision, migration.down_revision) == (STAGE14, PREVIOUS)
    assert len(migration.REFERENCE_SETS) == 22 and len(migration.VALUE_IDS) == 80
    assert len(migration.PERMISSIONS) == 10

    async def counts():
        async with w.env.database.session_factory() as db, db.begin():
            return (
                await db.scalar(
                    select(func.count())
                    .select_from(ReferenceValue)
                    .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                    .where(ReferenceSet.code.like("ng_otp_%"))
                ),
                await db.scalar(select(func.count()).select_from(Permission)),
                await db.scalar(select(func.count()).select_from(ClinicalRuleValue)),
            )

    before = await counts()
    # Stage 15 adds four permissions at head (otp.exits.*, cmam.episodes.close) and the
    # four-value ng_otp_exit_category set, so head holds 80 + 4 ng_otp_* values. Stage 16 adds
    # five transfers.* permissions (its reason sets are not ng_otp_*); Stage 17 adds three
    # otp.home_visits.* permissions (its reason sets are not ng_otp_* either). Stage 18 adds
    # ng_otp_oedema_grade.no_oedema and 14 values to the same rule set. Stage 20 adds the
    # reports.read permission.
    assert before == (85, 62, len(migration.RULE_VALUES) + 14)
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
    assert await counts() == before
    # At head the set also holds the Stage 18 values, so this seed (which checks the whole set)
    # refuses instead of writing anything.
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_fmoh_cmam_2010.*conflicts"):
            await connection.run_sync(migration.seed_rule_set)
    assert await counts() == before

    async with w.env.database.session_factory() as db, db.begin():
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.in_(list(migration.PERMISSIONS)))
            )
        )
        assert grants == {("system_administrator", code) for code in migration.PERMISSIONS}
        outcomes = {
            value.code: value.label
            for value in await db.scalars(
                select(ReferenceValue)
                .join(ReferenceSet)
                .where(ReferenceSet.code == "ng_otp_visit_outcome")
            )
        }
        assert outcomes["recovered"] == "R = Recovered"
        assert outcomes["refused_inpatient_care"] == "R = Refused inpatient care"
        assert len(outcomes) == 7
        await db.execute(
            update(ReferenceValue)
            .where(ReferenceValue.id == migration.VALUE_IDS[("ng_otp_rutf_test", "good")])
            .values(label="Good (edited)")
        )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_otp_rutf_test.good conflicts"):
            await connection.run_sync(migration.seed_reference_sets)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ReferenceValue)
            .where(ReferenceValue.id == migration.VALUE_IDS[("ng_otp_rutf_test", "good")])
            .values(label="Good")
        )
        await db.execute(
            update(ClinicalRuleValue)
            .where(ClinicalRuleValue.rule_key == "otp.defaulter.consecutive_absences")
            .values(value=2)
        )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_fmoh_cmam_2010.*conflicts"):
            await connection.run_sync(migration.seed_rule_set)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ClinicalRuleValue)
            .where(ClinicalRuleValue.rule_key == "otp.defaulter.consecutive_absences")
            .values(value=3)
        )

    # A clean disposable roundtrip restores the Stage 13 schema and re-applies the seeds.
    await w.env.migrate(PREVIOUS, downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(
            select(func.count()).select_from(ReferenceSet).where(ReferenceSet.code.like("ng_otp_%"))
        )
        assert await db.scalar(select(func.count()).select_from(Permission)) == 39
        assert not await db.scalar(text("SELECT to_regclass('otp_treatment_records')"))
        assert not await db.scalar(
            text(
                "SELECT count(*) FROM pg_constraint "
                "WHERE conname = 'ck_audit_events_category_valid' "
                "AND pg_get_constraintdef(oid) LIKE '%clinical_rules%' "
                "AND connamespace = current_schema()::regnamespace"
            )
        )
    await w.env.migrate()
    assert await counts() == before
    async with w.env.database.engine.begin() as connection:

        def check_schema(sync_connection):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync_connection
            command.check(config)

        await connection.run_sync(check_schema)
