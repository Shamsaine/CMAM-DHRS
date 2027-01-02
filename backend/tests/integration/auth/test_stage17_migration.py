"""Stage 17 migration: exact, idempotent, admin-only seeds; one downgrade refusal per kind of
Stage 17 data (kinds only, no values); roundtrip without data. Runs in the disposable per-test
database."""

from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from test_otp_admissions import HEAD, allow_otp, check_schema_matches_models, load_migration
from test_otp_attendance import ALL, absence
from test_otp_exits import admitted, record_exit

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.access.permissions import PERMISSIONS as REGISTERED
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
STAGE17 = "b6d2e8f4a913"
PARENT = "e3a8c51f7d29"
PERMISSIONS = ["otp.home_visits.read", "otp.home_visits.create", "otp.home_visits.correct"]
REASONS = {
    "ng_home_visit_reason": {
        "absenteeism": "Absenteeism",
        "defaulting": "Defaulting",
        "death": "Death",
        "missing_patient": "Missing patients",
        "recent_transfer": (
            "Children recently transferred from stabilisation care to OTP or vice versa"
        ),
        "not_progressing": "Children not progressing as expected during treatment in OTP",
        "refused_stabilisation_care": (
            "Family refuses Stabilisation care despite health worker’s advice"
        ),
    },
    "ng_non_attendance_reason": {
        "clinic_schedule": "Clinic schedules making OTP service inaccessible",
        "staff_attitude": "Poor attitude of health care staff",
        "lack_of_understanding": "Lack of understanding by caregiver",
        "cultural_barriers": (
            "Cultural barriers (e.g. male permission / male relative needed to attend OTP)"
        ),
        "migration": "Migration to another location",
        "death_of_child": "Death of the child",
        "physical_or_climatic_barriers": "Physical or climatic barriers",
        "harvesting_or_planting_season": "Harvesting / planting season",
        "distance": "Distance",
        "cost_of_transport": "Cost of transport",
    },
}


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def execute(world, statement, **params):
    async with world.env.database.engine.begin() as connection:
        return await connection.execute(text(statement), params)


async def totals(world):
    async with world.env.database.session_factory() as db, db.begin():
        return (
            await db.scalar(select(func.count()).select_from(Permission)),
            await db.scalar(select(func.count()).select_from(ReferenceSet)),
            await db.scalar(select(func.count()).select_from(ReferenceValue)),
        )


async def test_stage17_seeds_are_exact_idempotent_and_admin_only(world):
    w = world
    migration = load_migration(STAGE17)
    assert HEAD == await version(w) != STAGE17
    assert (migration.revision, migration.down_revision) == (STAGE17, PARENT)
    assert migration.PERMISSIONS == {code: REGISTERED[code] for code in PERMISSIONS}
    async with w.env.database.session_factory() as db, db.begin():
        for set_code, labels in REASONS.items():
            reference_set = await db.scalar(
                select(ReferenceSet).where(ReferenceSet.code == set_code)
            )
            assert reference_set.id == migration.SET_IDS[set_code] and reference_set.is_system
            values = list(
                await db.scalars(
                    select(ReferenceValue)
                    .where(ReferenceValue.reference_set_id == reference_set.id)
                    .order_by(ReferenceValue.sort_order)
                )
            )
            assert [value.code for value in values] == list(labels)
            assert {value.code: value.label for value in values} == labels
            assert all("Recording only" in value.description for value in values)
            assert all(len(value.label) <= 150 for value in values)
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.in_(PERMISSIONS))
            )
        )
        assert grants == {("system_administrator", code) for code in PERMISSIONS}
        # A home visit is not a visit outcome or an exit category.
        outcome_codes = set(
            await db.scalars(
                select(ReferenceValue.code)
                .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                .where(ReferenceSet.code == "ng_otp_visit_outcome")
            )
        )
        assert "home_visit" not in outcome_codes
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
    # 62 at head: Stage 20 adds reports.read.
    assert await totals(w) == (62, 31, 128)
    await execute(
        w,
        "UPDATE reference_values SET label = 'Away' WHERE id = CAST(:id AS UUID)",
        id=str(migration.VALUE_IDS[("ng_non_attendance_reason", "migration")]),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_non_attendance_reason.migration"):
            await connection.run_sync(migration.seed_reference_sets)
    await execute(
        w,
        "UPDATE permissions SET name = 'Other' WHERE code = 'otp.home_visits.read'",
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="otp.home_visits.read"):
            await connection.run_sync(migration.seed_permissions)


async def test_stage17_downgrade_refuses_each_kind_of_stage17_data_naming_kinds_only(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 17 downgrade refused: " + reason) as failure:
            await w.env.migrate(PARENT, downgrade=True)
        for value in ("alive", "Absenteeism", admission["id"], "2025-0"):
            assert value not in str(failure.value)
        assert await version(w) == HEAD

    # Raw rows (no audit) isolate each reason; the audit check runs last.
    await execute(
        w,
        "INSERT INTO otp_home_visits (id, otp_admission_id, status, requested_on, "
        "requested_by_user_id) VALUES (gen_random_uuid(), CAST(:admission AS UUID), "
        "'requested', DATE '2025-03-25', CAST(:user AS UUID))",
        admission=admission["id"],
        user=str(w.worker.id),
    )
    await refused("home visits exist")
    await execute(w, "DELETE FROM otp_home_visits")

    record = (
        await record_exit(
            w, admission["id"], exit_category_code="defaulter", exit_date="2025-03-24"
        )
    ).json()
    await execute(
        w,
        "INSERT INTO otp_exit_follow_up_reports (id, otp_exit_record_id, learned_on, "
        "recorded_by_user_id) VALUES (gen_random_uuid(), CAST(:exit AS UUID), DATE '2025-04-02', "
        "CAST(:user AS UUID))",
        exit=record["id"],
        user=str(w.worker.id),
    )
    await refused("death reports exist")
    await execute(w, "DELETE FROM otp_exit_follow_up_reports")
    await execute(w, "UPDATE otp_exit_records SET defaulter_confirmed_on = DATE '2025-03-24'")
    await refused("defaulter confirmation dates exist")
    await execute(w, "UPDATE otp_exit_records SET defaulter_confirmed_on = NULL")

    await execute(
        w,
        "INSERT INTO component_transfers (id, episode_id, from_component_id, to_component_id, "
        "source_enrollment_id, origin_location_id, destination_name_as_recorded, status, "
        "transfer_date, outcome_date, recorded_by_user_id, outcome_recorded_by_user_id, "
        "death_recorded_after_closure) SELECT gen_random_uuid(), e.episode_id, e.component_id, "
        "(SELECT id FROM programme_components WHERE code = 'inpatient_care'), e.id, "
        "e.service_location_id, 'Unregistered Clinic', 'died_in_transit', DATE '2025-03-20', "
        "DATE '2025-03-21', CAST(:user AS UUID), CAST(:user AS UUID), true "
        "FROM component_enrollments e WHERE e.id = CAST(:enrollment AS UUID)",
        user=str(w.worker.id),
        enrollment=admission["component_enrollment"]["id"],
    )
    await refused("deaths in transit recorded after a manual Episode closure exist")
    await execute(w, "DELETE FROM component_transfers")

    # A died exit dated before recorded absences: Stage 16 would have refused it.
    _, second = await admitted(w)
    await absence(w, second["id"], "2025-03-10")
    await absence(w, second["id"], "2025-03-17")
    await record_exit(w, second["id"], exit_category_code="died", exit_date="2025-03-12")
    await refused("died exits dated before recorded absences exist")
    await execute(
        w,
        "UPDATE otp_exit_records SET exit_date = DATE '2025-03-17' WHERE otp_admission_id = "
        "CAST(:admission AS UUID)",
        admission=second["id"],
    )

    async with w.env.database.session_factory() as db, db.begin():
        await AuditService(db).record_event(
            EventCode.OTP_HOME_VISIT_RECORDED,
            actor_user_id=w.worker.id,
            resource_type="otp_home_visit",
            resource_id=UUID(admission["id"]),
            location_id=UUID(w.nodes["af"]["id"]),
            details={"otp_admission_id": admission["id"]},
        )
    await refused("Stage 17 home visit or exit follow-up audit history exists")


async def test_stage17_roundtrip_without_stage17_data(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    await absence(w, admission["id"], "2025-03-10")
    await record_exit(w, admission["id"], exit_category_code="defaulter", exit_date="2025-03-24")
    await w.env.migrate(PARENT, downgrade=True)
    assert await version(w) == PARENT
    async with w.env.database.session_factory() as db, db.begin():
        for table in (
            "otp_home_visits",
            "otp_home_visit_reasons",
            "otp_home_visit_absence_reasons",
            "otp_exit_follow_up_reports",
        ):
            assert not await db.scalar(text(f"SELECT to_regclass('{table}')"))
        for table, column in (
            ("otp_exit_records", "defaulter_confirmed_on"),
            ("component_transfers", "death_recorded_after_closure"),
        ):
            assert not await db.scalar(
                text(
                    "SELECT count(*) FROM information_schema.columns WHERE table_name = "
                    f"'{table}' AND column_name = '{column}' AND table_schema = current_schema()"
                )
            )
        assert await db.scalar(text("SELECT count(*) FROM otp_exit_records")) == 1
        assert await db.scalar(text("SELECT count(*) FROM otp_follow_up_visits")) == 1
    assert await totals(w) == (58, 29, 110)
    await w.env.migrate()
    assert await version(w) == HEAD
    # 62 at head: Stage 20 adds reports.read.
    assert await totals(w) == (62, 31, 128)
    async with w.env.database.session_factory() as db, db.begin():
        # The upgrade changes no existing data and writes no audit events.
        assert (
            await db.scalar(
                text("SELECT count(*) FROM otp_exit_records WHERE defaulter_confirmed_on IS NULL")
            )
            == 1
        )
        assert not await db.scalar(
            text(
                "SELECT count(*) FROM audit_events WHERE event_code LIKE 'OTP.HOME_VISIT%' "
                "OR event_code LIKE 'OTP.EXIT_FOLLOW_UP%'"
            )
        )
        assert not await db.scalar(
            text("SELECT count(*) FROM component_transfers WHERE death_recorded_after_closure")
        )
    await check_schema_matches_models(w)
