"""Stage 16 migration: exact, idempotent, admin-only seeds; one downgrade refusal per kind of
Stage 16 data (ids only); roundtrip without data. Runs in the disposable per-test database."""

from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from test_otp_admissions import HEAD, allow_otp, check_schema_matches_models, load_migration
from test_otp_exits import EXIT_ALL, admitted
from test_transfers import TRANSFER_PERMISSIONS

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
STAGE16 = "e3a8c51f7d29"
PARENT = "9d41f6b2c7e3"
REASONS = {
    "ng_transfer_reason_to_inpatient": {
        "anorexia": "Anorexia",
        "acutely_ill": "Acutely Ill",
        "oedema": "Oedema",
        "no_weight_gain": "No Weight Gain",
        "other": "Other",
    },
    "ng_transfer_reason_to_outpatient": {
        "good_appetite": "Good appetite",
        "no_complications": "No complications",
        "ready_for_recovery_phase": "Ready for recovery phase",
        "return_to_otp": "Return to OTP",
        "other": "Other",
    },
}


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def execute(world, statement, **params):
    async with world.env.database.engine.begin() as connection:
        return await connection.execute(text(statement), params)


async def test_stage16_is_head_and_seeds_are_exact_idempotent_and_admin_only(world):
    w = world
    migration = load_migration(STAGE16)
    # Stage 17 is the head above it; Stage 16 seeds are unchanged there.
    assert await version(w) == HEAD
    assert (migration.revision, migration.down_revision) == (STAGE16, PARENT)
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
            assert {value.code: value.label for value in values} == labels
            assert [value.code for value in values] == list(labels)
            assert all("Recording only" in value.description for value in values)
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.in_(TRANSFER_PERMISSIONS))
            )
        )
        assert grants == {("system_administrator", code) for code in TRANSFER_PERMISSIONS}
        # Transfers are not exit categories.
        exit_codes = set(
            await db.scalars(
                select(ReferenceValue.code)
                .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                .where(ReferenceSet.code == "ng_otp_exit_category")
            )
        )
        assert exit_codes == {"recovered", "defaulter", "died", "non_recovered"}
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == 61
        assert await db.scalar(select(func.count()).select_from(ReferenceSet)) == 31
        assert await db.scalar(select(func.count()).select_from(ReferenceValue)) == 128
    await execute(
        w,
        "UPDATE reference_values SET label = 'Not eating' WHERE id = CAST(:id AS UUID)",
        id=str(migration.VALUE_IDS[("ng_transfer_reason_to_inpatient", "anorexia")]),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_transfer_reason_to_inpatient.anorexia"):
            await connection.run_sync(migration.seed_reference_sets)


async def test_stage16_downgrade_refuses_each_kind_of_stage16_data_listing_ids_only(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 16 downgrade refused: " + reason) as failure:
            await w.env.migrate(PARENT, downgrade=True)
        for value in ("Unregistered Clinic", "pending", "died_in_transit", "anorexia"):
            assert value not in str(failure.value)
        # One transaction: the Stage 17 downgrade above it is rolled back as well.
        assert await version(w) == HEAD

    # Raw rows (no audit) isolate each reason; the API path writes audit events (last check).
    transfer = await execute(
        w,
        "INSERT INTO component_transfers (id, episode_id, from_component_id, to_component_id, "
        "source_enrollment_id, origin_location_id, destination_name_as_recorded, status, "
        "transfer_date, recorded_by_user_id) SELECT gen_random_uuid(), e.episode_id, "
        "e.component_id, (SELECT id FROM programme_components WHERE code = 'inpatient_care'), "
        "e.id, e.service_location_id, 'Unregistered Clinic', 'pending', DATE '2025-03-20', "
        "CAST(:user AS UUID) FROM component_enrollments e WHERE e.id = CAST(:enrollment AS UUID) "
        "RETURNING id",
        user=str(w.worker.id),
        enrollment=admission["component_enrollment"]["id"],
    )
    transfer_id = str(transfer.scalar_one())
    await refused("transfer records exist")
    await execute(
        w,
        "UPDATE component_transfers SET status = 'died_in_transit', outcome_date = DATE "
        "'2025-03-21', outcome_recorded_by_user_id = recorded_by_user_id, "
        "episode_closed_by_outcome = true",
    )
    await refused("CMAM Episodes closed by a transfer outcome exist")
    await execute(w, "UPDATE component_transfers SET episode_closed_by_outcome = false")
    await execute(
        w,
        "UPDATE otp_admissions SET inbound_transfer_id = CAST(:transfer AS UUID)",
        transfer=transfer_id,
    )
    await refused("OTP admissions that received a transfer exist")
    await execute(w, "UPDATE otp_admissions SET inbound_transfer_id = NULL")
    await execute(w, "DELETE FROM component_transfers")
    async with w.env.database.session_factory() as db, db.begin():
        await AuditService(db).record_event(
            EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED,
            actor_user_id=w.worker.id,
            resource_type="component_enrollment",
            resource_id=UUID(admission["component_enrollment"]["id"]),
            location_id=UUID(w.nodes["af"]["id"]),
            details={"component_code": "outpatient_care", "episode_id": admission["episode"]["id"]},
        )
    await refused("Stage 16 transfer or reinstatement audit history exists")


async def test_stage16_roundtrip_without_stage16_data(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    await admitted(w)
    await w.env.migrate(PARENT, downgrade=True)
    assert await version(w) == PARENT
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('component_transfers')"))
        assert not await db.scalar(text("SELECT to_regclass('component_transfer_reasons')"))
        assert not await db.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns WHERE table_schema = "
                "current_schema() AND table_name = 'otp_admissions' "
                "AND column_name = 'inbound_transfer_id'"
            )
        )
        assert await db.scalar(select(func.count()).select_from(Permission)) == 53
        assert await db.scalar(select(func.count()).select_from(ReferenceSet)) == 27
        assert await db.scalar(select(func.count()).select_from(ReferenceValue)) == 100
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
    await w.env.migrate()
    assert await version(w) == HEAD
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == 61
        assert await db.scalar(select(func.count()).select_from(ReferenceSet)) == 31
        assert await db.scalar(select(func.count()).select_from(ReferenceValue)) == 128
        # The upgrade changes no existing data and writes no audit events.
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
        assert not await db.scalar(
            text("SELECT count(*) FROM audit_events WHERE event_code LIKE 'CMAM.TRANSFER%'")
        )
    await check_schema_matches_models(w)
