"""Stage 15 migrations: Part A (D6 card removal) refusals and roundtrip; Part B seeds and
downgrade refusals. Every check runs in the disposable per-test database."""

from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from test_otp_admissions import (
    HEAD,
    OTP,
    PRE_D6,
    allow_otp,
    check_schema_matches_models,
    load_migration,
    minimal_body,
    relabel_admissions,
)
from test_otp_exits import EXIT_ALL, admitted, new_child, record_exit

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
PART_A = "7c3e5d19a2b8"
PART_B = "9d41f6b2c7e3"  # Stages 16 (e3a8c51f7d29) and 17 (b6d2e8f4a913) are above it.
STAGE15_PERMISSIONS = {
    "otp.exits.read",
    "otp.exits.create",
    "otp.exits.correct",
    "cmam.episodes.close",
}


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def execute(world, statement, **params):
    async with world.env.database.engine.begin() as connection:
        return await connection.execute(text(statement), params)


# Part A -------------------------------------------------------------------------------------


async def test_part_a_upgrade_refuses_legacy_data_listing_ids_only(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child = await new_child(w)
    created = await w.env.client.post(
        OTP, headers=w.worker_headers, json=minimal_body(w, child["id"])
    )
    assert created.status_code == 201, created.text
    admission_id = created.json()["id"]
    visit = await w.env.client.post(
        f"{OTP}/{admission_id}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
    )
    visit_id = visit.json()["id"]
    await w.env.migrate(PRE_D6, downgrade=True)
    assert await version(w) == PRE_D6
    stage12 = load_migration("d4229f3cb64a")
    stage13 = load_migration("b587906074b5")

    async def refused(fragment, row_id):
        with pytest.raises(RuntimeError, match="Stage 15 Part A upgrade refused") as failure:
            await w.env.migrate()
        message = str(failure.value)
        assert fragment in message and row_id in message
        for value in ("Volunteer Halima", "Faint pallor", "community_volunteer", "passed"):
            assert value not in message
        assert await version(w) == PRE_D6

    await relabel_admissions(w, legacy=True)
    await refused("captured on the Ethiopian card", admission_id)
    await relabel_admissions(w, legacy=False)

    for column, value in (
        ("referrer_name", "'Volunteer Halima'"),
        ("admission_type_id", f"'{stage12.VALUE_IDS[('otp_admission_type', 'new_case')]}'"),
        ("readmission_relapse", "false"),
        ("wfh_as_recorded", "'-3.2'"),
    ):
        await execute(w, f"UPDATE otp_admissions SET {column} = {value}")  # noqa: S608
        await refused("otp_admissions rows hold values in Ethiopian-only columns", admission_id)
        await execute(w, f"UPDATE otp_admissions SET {column} = NULL")  # noqa: S608
    for column, value in (
        ("week_number", "1"),
        ("anaemia_palmar_pallor_as_recorded", "'Faint pallor'"),
        ("other_medication", "'x'"),
    ):
        await execute(w, f"UPDATE otp_follow_up_visits SET {column} = {value}")  # noqa: S608
        await refused("otp_follow_up_visits rows hold values in Ethiopian-only columns", visit_id)
        await execute(w, f"UPDATE otp_follow_up_visits SET {column} = NULL")  # noqa: S608

    legacy_referral = stage12.VALUE_IDS[("otp_referral_source", "community_volunteer")]
    await execute(
        w,
        "UPDATE otp_admissions SET referral_source_id = CAST(:id AS UUID)",
        id=str(legacy_referral),
    )
    await refused("otp_admissions rows reference Ethiopian-card reference values", admission_id)
    await execute(w, "UPDATE otp_admissions SET referral_source_id = NULL")
    legacy_rutf = stage13.VALUE_IDS[("otp_rutf_test", "passed")]
    await execute(
        w, "UPDATE otp_follow_up_visits SET rutf_test_id = CAST(:id AS UUID)", id=str(legacy_rutf)
    )
    await refused("otp_follow_up_visits rows reference Ethiopian-card reference values", visit_id)
    await execute(w, "UPDATE otp_follow_up_visits SET rutf_test_id = NULL")

    # Nothing to refuse: the upgrade keeps the rows and removes only the structure and lists.
    await w.env.migrate()
    assert await version(w) == HEAD
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
        assert await db.scalar(text("SELECT count(*) FROM otp_follow_up_visits")) == 1
        for set_code in (*stage12.SET_IDS, *stage13.SET_IDS):
            assert not await db.scalar(
                select(func.count()).select_from(ReferenceSet).where(ReferenceSet.code == set_code)
            )
        columns = set(
            await db.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name IN ('otp_admissions', 'otp_follow_up_visits')"
                )
            )
        )
        assert (
            not {
                "referrer_name",
                "admission_type_id",
                "admission_route_id",
                "readmission_relapse",
                "additional_information",
                "admission_criterion_other",
                "wfh_as_recorded",
                "week_number",
                "anaemia_palmar_pallor_as_recorded",
                "skin_infection",
                "action_needed",
                "other_medication",
            }
            & columns
        )
        definition = await db.scalar(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_otp_admissions_form_version_valid' "
                "AND connamespace = current_schema()::regnamespace"
            )
        )
        assert "ng_fmoh_2010_annex6_otp_card" in definition and "et_" not in definition
    await check_schema_matches_models(w)


async def test_part_a_roundtrip_restores_structure_and_seeds_exactly(world):
    w = world
    stage12 = load_migration("d4229f3cb64a")
    stage13 = load_migration("b587906074b5")
    part_a = load_migration(PART_A)
    assert (part_a.revision, part_a.down_revision) == (PART_A, PRE_D6)

    async def snapshot():
        async with w.env.database.session_factory() as db, db.begin():
            return {
                "values": sorted(
                    (str(r.id), str(r.reference_set_id), r.code, r.label, r.description)
                    for r in await db.scalars(
                        select(ReferenceValue).where(
                            ReferenceValue.reference_set_id.in_(
                                [*stage12.SET_IDS.values(), *stage13.SET_IDS.values()]
                            )
                        )
                    )
                ),
                "columns": sorted(
                    tuple(row)
                    for row in await db.execute(
                        text(
                            "SELECT table_name, column_name, data_type, is_nullable, "
                            "character_maximum_length FROM information_schema.columns "
                            "WHERE table_schema = current_schema() "
                            "AND table_name IN ('otp_admissions', 'otp_follow_up_visits')"
                        )
                    )
                ),
                "constraints": sorted(
                    tuple(row)
                    for row in await db.execute(
                        text(
                            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                            "WHERE connamespace = current_schema()::regnamespace "
                            "AND conrelid::regclass::text IN "
                            "('otp_admissions', 'otp_follow_up_visits')"
                        )
                    )
                ),
                "indexes": sorted(
                    tuple(row)
                    for row in await db.execute(
                        text(
                            "SELECT indexname, indexdef FROM pg_indexes "
                            "WHERE schemaname = current_schema() "
                            "AND tablename IN ('otp_admissions', 'otp_follow_up_visits')"
                        )
                    )
                ),
            }

    await w.env.migrate(PRE_D6, downgrade=True)
    before = await snapshot()
    assert len(before["values"]) == 23
    await w.env.migrate(PART_A)
    removed = await snapshot()
    assert removed["values"] == []
    await w.env.migrate(PRE_D6, downgrade=True)
    assert await snapshot() == before
    await w.env.migrate()
    assert await version(w) == HEAD
    await check_schema_matches_models(w)


# Part B -------------------------------------------------------------------------------------


async def test_part_b_seeds_are_exact_idempotent_and_admin_only(world):
    w = world
    migration = load_migration(PART_B)
    assert (migration.revision, migration.down_revision) == (PART_B, PART_A)
    async with w.env.database.session_factory() as db, db.begin():
        reference_set = await db.scalar(
            select(ReferenceSet).where(ReferenceSet.code == "ng_otp_exit_category")
        )
        assert reference_set.id == migration.SET_ID and reference_set.is_system
        values = {
            value.code: value
            for value in await db.scalars(
                select(ReferenceValue)
                .where(ReferenceValue.reference_set_id == reference_set.id)
                .order_by(ReferenceValue.sort_order)
            )
        }
        assert {code: value.label for code, value in values.items()} == {
            "recovered": "Recovered",
            "defaulter": "Defaulter",
            "died": "Death",
            "non_recovered": "Non recovered",
        }
        assert all("Table 7.2" in v.description for v in values.values())
        assert "Absent during three consecutive visits" in values["defaulter"].description
        assert "four months" in values["non_recovered"].description
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.in_(list(STAGE15_PERMISSIONS)))
            )
        )
        assert grants == {("system_administrator", code) for code in STAGE15_PERMISSIONS}
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_set)
            await connection.run_sync(migration.seed_permissions)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == 62
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceValue)
                .where(ReferenceValue.reference_set_id == migration.SET_ID)
            )
            == 4
        )
    await execute(
        w,
        "UPDATE reference_values SET label = 'Cured' WHERE id = CAST(:id AS UUID)",
        id=str(migration.VALUE_IDS["recovered"]),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_otp_exit_category.recovered conflicts"):
            await connection.run_sync(migration.seed_reference_set)


async def test_part_b_downgrade_refuses_each_kind_of_stage15_data(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    _, later = await admitted(w)

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 15 downgrade refused: " + reason):
            await w.env.migrate(PART_A, downgrade=True)
        assert await version(w) == HEAD

    async def insert_exit(closed):
        recovered = load_migration(PART_B).VALUE_IDS["recovered"]
        await execute(
            w,
            "INSERT INTO otp_exit_records (id, otp_admission_id, exit_category_id, exit_date, "
            "episode_closed_by_exit, recorded_by_user_id) VALUES (gen_random_uuid(), "
            "CAST(:admission AS UUID), CAST(:category AS UUID), DATE '2025-04-28', :closed, "
            "CAST(:user AS UUID))",
            admission=admission["id"],
            category=str(recovered),
            closed=closed,
            user=str(w.worker.id),
        )

    # Raw rows (no audit) isolate each reason; the API path is covered below.
    await insert_exit(False)
    await refused("OTP exit records exist")
    await execute(w, "UPDATE otp_exit_records SET episode_closed_by_exit = true")
    await refused("CMAM Episodes closed by an OTP exit exist")
    await execute(w, "DELETE FROM otp_exit_records")
    await execute(
        w,
        "UPDATE otp_admissions SET previous_otp_admission_id = CAST(:previous AS UUID) "
        "WHERE id = CAST(:id AS UUID)",
        previous=admission["id"],
        id=later["id"],
    )
    await refused("OTP readmission links exist")
    await execute(w, "UPDATE otp_admissions SET previous_otp_admission_id = NULL")
    async with w.env.database.session_factory() as db, db.begin():
        await AuditService(db).record_event(
            EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED,
            actor_user_id=w.worker.id,
            resource_type="cmam_episode",
            resource_id=UUID(admission["episode"]["id"]),
            location_id=UUID(w.nodes["af"]["id"]),
            details={"patient_id": admission["patient"]["id"], "changed_fields": ["closed_on"]},
        )
    await refused("Stage 15 exit or episode close-date audit history exists")


async def test_part_b_roundtrip_without_stage15_data(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child = await new_child(w)
    created = await w.env.client.post(
        OTP, headers=w.worker_headers, json=minimal_body(w, child["id"])
    )
    assert created.status_code == 201
    await w.env.migrate(PART_A, downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('otp_exit_records')"))
        assert not await db.scalar(
            select(func.count())
            .select_from(ReferenceSet)
            .where(ReferenceSet.code == "ng_otp_exit_category")
        )
        assert not await db.scalar(
            select(func.count())
            .select_from(Permission)
            .where(Permission.code.in_(list(STAGE15_PERMISSIONS)))
        )
        assert await db.scalar(select(func.count()).select_from(Permission)) == 49
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
    await w.env.migrate()
    assert await version(w) == HEAD
    # Recording an exit works again after the re-upgrade, and then blocks the downgrade.
    await allow_otp(w, permissions=EXIT_ALL, code="after_roundtrip")
    await record_exit(w, created.json()["id"])
    with pytest.raises(RuntimeError, match="Stage 15 downgrade refused"):
        await w.env.migrate(PART_A, downgrade=True)
    await check_schema_matches_models(w)
