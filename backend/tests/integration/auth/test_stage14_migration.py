"""Stage 14 migration: legacy backfill, exact MUAC conversion, seeds and safe downgrade."""

import importlib.util
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select, text, update
from test_otp_admissions import OTP, allow_otp
from test_otp_nigerian import NG_ALL, admit_ng
from test_sfp import patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.clinical_rules.models import ClinicalRuleSet, ClinicalRuleValue
from cmam_dhrs.modules.otp.models import OtpAdmission
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
HEAD = "5e7c2a91d4f3"
PREVIOUS = "b587906074b5"
LEGACY = "et_otp_treatment_followup_card"


def stage14_migration():
    path = next(Path("alembic/versions").glob(HEAD + "_*.py"))
    spec = importlib.util.spec_from_file_location("stage14_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def legacy_admission(world, monkeypatch, name, muac_mm, dob):
    """A pre-Stage-14 style record: legacy card values, created by re-opening legacy writes."""
    child = await patient(world, name=name, dob=dob)
    monkeypatch.setattr("cmam_dhrs.modules.otp.service.RETIRED", frozenset())
    response = await world.env.client.post(
        OTP,
        headers=world.worker_headers,
        json={
            "form_version": LEGACY,
            "patient_id": child["id"],
            "service_location_id": world.nodes["af"]["id"],
            "admission_date": "2025-03-03",
            "admission_type_code": "new_case",
            "muac_mm": muac_mm,
        },
    )
    monkeypatch.undo()
    assert response.status_code == 201, response.text
    admission = response.json()
    visit = await world.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=world.worker_headers,
        json={"visit_date": "2025-03-10", "week_number": 1, "muac_mm": muac_mm + 2},
    )
    assert visit.status_code == 201, visit.text
    return admission, visit.json()


async def test_upgrade_backfills_legacy_version_and_converts_muac_exactly(world, monkeypatch):
    w = world
    await allow_otp(w, permissions=NG_ALL, code="migration_worker")
    first, first_visit = await legacy_admission(w, monkeypatch, "Amina Okafor", 115, "2021-01-05")
    second, _ = await legacy_admission(w, monkeypatch, "Bello Musa", 120, "2022-06-10")
    async with w.env.database.session_factory() as db, db.begin():
        audit_before = await db.scalar(select(func.count()).select_from(AuditEvent))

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
        await w.env.migrate()
    assert second["id"] in str(failure.value) and "11.55" not in str(failure.value)
    assert await version(w) == PREVIOUS
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            text("UPDATE otp_admissions SET muac_cm = 11.6 WHERE id = CAST(:id AS UUID)"),
            {"id": second["id"]},
        )
    with pytest.raises(RuntimeError, match="otp_follow_up_visits rows") as failure:
        await w.env.migrate()
    assert first_visit["id"] in str(failure.value)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            text("UPDATE otp_follow_up_visits SET muac_cm = 11.7 WHERE id = CAST(:id AS UUID)"),
            {"id": first_visit["id"]},
        )

    await w.env.migrate()
    assert await version(w) == HEAD
    async with w.env.database.session_factory() as db, db.begin():
        admissions = {str(a.id): a for a in await db.scalars(select(OtpAdmission))}
        assert {k: (a.form_version, a.muac_mm) for k, a in admissions.items()} == {
            first["id"]: (LEGACY, 115),
            second["id"]: (LEGACY, 116),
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
    restored = await w.env.client.get(f"{OTP}/{first['id']}", headers=w.worker_headers)
    assert restored.json()["form_version"] == LEGACY and restored.json()["muac_mm"] == 115


async def test_downgrade_refuses_when_stage14_data_exists(world, monkeypatch):
    w = world
    await allow_otp(w, permissions=NG_ALL, code="refusal_worker")
    legacy, _ = await legacy_admission(w, monkeypatch, "Chidi Eze", 118, "2021-09-15")

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 14 downgrade refused: " + reason):
            await w.env.migrate(PREVIOUS, downgrade=True)
        assert await version(w) == HEAD

    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(OtpAdmission).where(OtpAdmission.id == UUID(legacy["id"])).values(muac_mm=10000)
        )
    await refused("MUAC values exceed")
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(OtpAdmission).where(OtpAdmission.id == UUID(legacy["id"])).values(muac_mm=118)
        )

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

    child = await patient(w, name="Dayo Adeyemi", dob="2022-11-20")
    await admit_ng(w, child["id"])
    await refused("Nigerian-card OTP admissions exist")
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 2


async def test_seeds_are_idempotent_conflict_refusing_and_admin_only(world):
    w = world
    migration = stage14_migration()
    assert (migration.revision, migration.down_revision) == (HEAD, PREVIOUS)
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
    assert before == (80, 49, len(migration.RULE_VALUES))
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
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
