import asyncio
import importlib.util
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from test_locations import grant, role

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.components import COMPONENT_IDS, COMPONENTS
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
CMAM = "/api/v1/cmam"
PATIENTS = "/api/v1/patients"
OPENED = date(2025, 1, 2)


async def make_patient(w, *, node="af", name="Remote Child", with_caregiver=False):
    payload = {
        "first_name": name.split()[0],
        "last_name": name.split()[-1],
        "registration_location_id": w.nodes[node]["id"],
    }
    if with_caregiver:
        payload["primary_caregiver"] = {
            "first_name": "Care",
            "last_name": "Contact",
            "phone_number": None,
        }
    response = await w.env.client.post(PATIENTS, headers=w.headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def stage7_migration():
    spec = importlib.util.spec_from_file_location(
        "stage7_migration", Path("alembic/versions/7a41c8d2e9f0_cmam_programme_episodes.py")
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def open_episode(w, patient_id, *, location="af", db=None):
    if db is None:
        async with w.env.database.session_factory() as session, session.begin():
            return await CmamService(session).open_episode(
                UUID(patient_id), OPENED, UUID(w.nodes[location]["id"]), w.admin.id
            )
    return await CmamService(db).open_episode(
        UUID(patient_id), OPENED, UUID(w.nodes[location]["id"]), w.admin.id
    )


async def test_components_are_exact_controlled_provisional_catalogue(world):
    w = world
    response = await w.env.client.get(CMAM + "/components", headers=w.worker_headers)
    assert response.status_code == 200, response.text
    values = response.json()
    assert {row["code"] for row in values} == {
        "supplementary_feeding",
        "outpatient_care",
        "inpatient_care",
    }
    assert len(values) == len(COMPONENTS) == 3
    assert all(row["is_active"] for row in values)
    assert all("PROVISIONAL" in row["validation_status"] for row in values)
    assert all("PROVISIONAL" in row["description"] for row in values)
    async with w.env.database.session_factory() as db, db.begin():
        rows = list(await db.scalars(select(ProgrammeComponent)))
        assert len(rows) == 3 and all(row.is_system for row in rows)
        assert len({row.code for row in rows}) == 3
        assert not await db.scalar(select(func.count()).select_from(CmamEpisode))
        assert not await db.scalar(select(func.count()).select_from(ComponentEnrollment))


async def test_episode_enrollment_lifecycle_overlap_history_and_close_rules(world):
    w = world
    patient = await make_patient(w)
    async with w.env.database.session_factory() as db, db.begin():
        service = CmamService(db)
        episode = await service.open_episode(
            UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )
        with pytest.raises(ApplicationError, match="already has an open"):
            await service.open_episode(
                UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
            )
        sfp = await service.start_component_enrollment(
            episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
        )
        otp = await service.start_component_enrollment(
            episode.id, "outpatient_care", UUID(w.nodes["afw"]["id"]), OPENED, w.admin.id
        )
        assert sfp.id != otp.id
        with pytest.raises(ApplicationError, match="active enrollment"):
            await service.start_component_enrollment(
                episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
            )
        with pytest.raises(ApplicationError, match="before closing"):
            await service.close_episode(episode.id, OPENED, w.admin.id)
        await service.end_component_enrollment(sfp.id, OPENED + timedelta(days=2), w.admin.id)
        next_sfp = await service.start_component_enrollment(
            episode.id,
            "supplementary_feeding",
            UUID(w.nodes["af"]["id"]),
            OPENED + timedelta(days=3),
            w.admin.id,
        )
        with pytest.raises(ApplicationError, match="before closing"):
            await service.close_episode(episode.id, OPENED + timedelta(days=4), w.admin.id)
        await service.end_component_enrollment(otp.id, OPENED + timedelta(days=4), w.admin.id)
        await service.end_component_enrollment(next_sfp.id, OPENED + timedelta(days=5), w.admin.id)
        with pytest.raises(ApplicationError, match="precede"):
            await service.close_episode(episode.id, OPENED - timedelta(days=1), w.admin.id)
        await service.close_episode(episode.id, OPENED + timedelta(days=5), w.admin.id)
        with pytest.raises(ApplicationError, match="already closed"):
            await service.close_episode(episode.id, OPENED + timedelta(days=6), w.admin.id)
        later = await service.open_episode(
            UUID(patient["id"]), OPENED + timedelta(days=6), UUID(w.nodes["af"]["id"]), w.admin.id
        )
        with pytest.raises(ApplicationError, match="closed Episode"):
            await service.start_component_enrollment(
                episode.id, "inpatient_care", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
            )
        assert later.id != episode.id
        history = await service.list_episode_enrollments(episode.id)
        assert len(history) == 3 and all(row.ended_on is not None for row in history)
        assert len({row.id for row in history}) == 3
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code.like("CMAM.%"),
                    AuditEvent.resource_id.in_([episode.id, sfp.id, otp.id, next_sfp.id]),
                )
            )
        )
        assert {row.event_code for row in events} == {
            EventCode.CMAM_EPISODE_OPENED.value,
            EventCode.CMAM_EPISODE_CLOSED.value,
            EventCode.CMAM_COMPONENT_ENROLLMENT_STARTED.value,
            EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED.value,
        }
        assert all(row.category == "cmam" and row.actor_user_id == w.admin.id for row in events)
        assert all(row.location_id is not None for row in events)
        assert all("patient name" not in str(row.details).lower() for row in events)


async def test_get_or_open_dates_inactive_location_and_component(world):
    w = world
    patient = await make_patient(w)
    async with w.env.database.session_factory() as db, db.begin():
        service = CmamService(db)
        existing = await service.get_or_open_episode(
            UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )
        again = await service.get_or_open_episode(
            UUID(patient["id"]), OPENED + timedelta(days=1), UUID(w.nodes["afw"]["id"]), w.admin.id
        )
        assert existing.id == again.id
        with pytest.raises(ApplicationError, match="future"):
            await service.open_episode(
                UUID(patient["id"]),
                utc_now().date() + timedelta(days=1),
                UUID(w.nodes["af"]["id"]),
                w.admin.id,
            )
        old_enrollment = await service.start_component_enrollment(
            existing.id,
            "outpatient_care",
            UUID(w.nodes["bf"]["id"]),
            OPENED,
            w.admin.id,
        )
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(Location).where(Location.id == UUID(w.nodes["bf"]["id"])).values(is_active=False)
        )
        await db.execute(
            update(ProgrammeComponent)
            .where(ProgrammeComponent.code == "inpatient_care")
            .values(is_active=False)
        )
    async with w.env.database.session_factory() as db, db.begin():
        service = CmamService(db)
        with pytest.raises(ApplicationError, match="active location"):
            await service.start_component_enrollment(
                existing.id, "outpatient_care", UUID(w.nodes["bf"]["id"]), OPENED, w.admin.id
            )
        with pytest.raises(ApplicationError, match="active component"):
            await service.start_component_enrollment(
                existing.id, "inpatient_care", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
            )
        with pytest.raises(ApplicationError, match="cannot precede"):
            await service.start_component_enrollment(
                existing.id,
                "outpatient_care",
                UUID(w.nodes["af"]["id"]),
                OPENED - timedelta(days=1),
                w.admin.id,
            )
        with pytest.raises(ApplicationError, match="active location"):
            await service.open_episode(
                UUID(patient["id"]), OPENED, UUID(w.nodes["bf"]["id"]), w.admin.id
            )
    historical = await w.env.client.get(
        CMAM + "/episodes/" + str(existing.id) + "/enrollments", headers=w.headers
    )
    assert historical.status_code == 200 and historical.json()["total"] == 1
    assert historical.json()["items"][0]["id"] == str(old_enrollment.id)
    assert historical.json()["items"][0]["service_location"]["id"] == w.nodes["bf"]["id"]


async def test_service_site_expands_patient_episode_search_duplicate_and_caregiver_reads(
    world,
):
    w = world
    patient = await make_patient(w, name="Remote Visible", with_caregiver=True)
    hidden = await make_patient(w, name="Hidden Branch")
    async with w.env.database.session_factory() as db, db.begin():
        service = CmamService(db)
        episode = await service.open_episode(
            UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )
        await service.start_component_enrollment(
            episode.id, "supplementary_feeding", UUID(w.nodes["bf"]["id"]), OPENED, w.admin.id
        )
        hidden_episode = await service.open_episode(
            UUID(hidden["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )

    await role(w, "remote_reader", ["patients.read", "patients.create", "patients.update"])
    await grant(w, code="remote_reader", node="b")
    headers = w.worker_headers
    detail = await w.env.client.get(PATIENTS + "/" + patient["id"], headers=headers)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["caregivers"]) == 1
    blocked = await w.env.client.get(PATIENTS + "/" + hidden["id"], headers=headers)
    assert blocked.status_code == 404
    listed = await w.env.client.get(PATIENTS, headers=headers, params={"q": "Remote Visible"})
    assert listed.status_code == 200 and listed.json()["total"] == 1
    hidden_search = await w.env.client.get(PATIENTS, headers=headers, params={"q": "Hidden Branch"})
    assert hidden_search.status_code == 200 and hidden_search.json()["total"] == 0
    dup = await w.env.client.post(
        PATIENTS + "/duplicate-check",
        headers=headers,
        json={
            "first_name": "Remote",
            "last_name": "Visible",
            "registration_location_id": w.nodes["bf"]["id"],
        },
    )
    assert dup.status_code == 200, dup.text
    assert [item["patient"]["id"] for item in dup.json()["candidates"]] == [patient["id"]]
    dup_hidden = await w.env.client.post(
        PATIENTS + "/duplicate-check",
        headers=headers,
        json={
            "first_name": "Hidden",
            "last_name": "Branch",
            "registration_location_id": w.nodes["bf"]["id"],
        },
    )
    assert dup_hidden.status_code == 200 and dup_hidden.json()["candidates"] == []
    no_update = await w.env.client.patch(
        PATIENTS + "/" + patient["id"], headers=headers, json={"first_name": "Changed"}
    )
    assert no_update.status_code in {403, 404}
    async with w.env.database.session_factory() as db:
        await CmamService(db).episode_page(
            AccessService(db, w.env.settings), w.worker.id, UUID(patient["id"]), PaginationParams()
        )
    episodes = await w.env.client.get(
        PATIENTS + "/" + patient["id"] + "/cmam-episodes", headers=headers
    )
    assert episodes.status_code == 200 and episodes.json()["total"] == 1
    visible_episode = await w.env.client.get(CMAM + "/episodes/" + str(episode.id), headers=headers)
    assert visible_episode.status_code == 200
    enrollments = await w.env.client.get(
        CMAM + "/episodes/" + str(episode.id) + "/enrollments", headers=headers
    )
    assert enrollments.status_code == 200 and enrollments.json()["total"] == 1
    hidden_episode_read = await w.env.client.get(
        CMAM + "/episodes/" + str(hidden_episode.id), headers=headers
    )
    assert hidden_episode_read.status_code == 404


async def test_internal_writers_compose_in_caller_transaction_and_rollback_audit_failure(
    world, monkeypatch
):
    w = world
    patient = await make_patient(w)
    async with w.env.database.session_factory() as db:
        with pytest.raises(RuntimeError, match="caller-owned"):
            await CmamService(db).open_episode(
                UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
            )
    async with w.env.database.session_factory() as db, db.begin():
        before_audit = await db.scalar(
            select(func.count()).select_from(AuditEvent).where(AuditEvent.event_code.like("CMAM.%"))
        )
    with pytest.raises(RuntimeError, match="later composed operation"):
        async with w.env.database.session_factory() as db, db.begin():
            service = CmamService(db)
            episode = await service.open_episode(
                UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
            )
            await service.start_component_enrollment(
                episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
            )
            raise RuntimeError("later composed operation failed")
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(CmamEpisode)) == 0
        assert await db.scalar(select(func.count()).select_from(ComponentEnrollment)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("CMAM.%"))
            )
            == before_audit
        )

    async def fail_audit(*args, **kwargs):
        raise RuntimeError("forced audit write failure")

    monkeypatch.setattr(AuditService, "record_event", fail_audit)
    with pytest.raises(RuntimeError, match="forced audit"):
        async with w.env.database.session_factory() as db, db.begin():
            await CmamService(db).open_episode(
                UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
            )
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(CmamEpisode)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("CMAM.%"))
            )
            == before_audit
        )


async def test_real_postgres_concurrency_open_and_component_pair_locks(world):
    w = world
    patient = await make_patient(w)

    async def open_once():
        try:
            async with w.env.database.session_factory() as db, db.begin():
                await CmamService(db).open_episode(
                    UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
                )
            return "opened"
        except ApplicationError:
            return "conflict"

    assert sorted(await asyncio.gather(open_once(), open_once())) == ["conflict", "opened"]
    async with w.env.database.session_factory() as db, db.begin():
        episode = await CmamService(db).get_open_episode(UUID(patient["id"]))
        episode_id = episode.id

    async def start(code):
        try:
            async with w.env.database.session_factory() as db, db.begin():
                return await CmamService(db).start_component_enrollment(
                    episode_id, code, UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
                )
        except ApplicationError as exc:
            return exc.code

    same_component = await asyncio.gather(
        start("supplementary_feeding"), start("supplementary_feeding")
    )
    assert sum(isinstance(value, ComponentEnrollment) for value in same_component) == 1
    assert "CMAM_ACTIVE_ENROLLMENT_EXISTS" in same_component
    separate_components = await asyncio.gather(start("outpatient_care"), start("inpatient_care"))
    assert all(isinstance(value, ComponentEnrollment) for value in separate_components)


async def test_database_partial_unique_foreign_keys_and_append_only_cmam_audit(world):
    w = world
    patient = await make_patient(w)
    async with w.env.database.session_factory() as db, db.begin():
        service = CmamService(db)
        episode = await service.open_episode(
            UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )
        first = await service.start_component_enrollment(
            episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
        )
        with pytest.raises(ApplicationError) as error:
            await service.start_component_enrollment(
                episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
            )
        assert error.value.code == "CMAM_ACTIVE_ENROLLMENT_EXISTS"
        rows = list(
            await db.scalars(
                select(AuditEvent).where(AuditEvent.resource_id.in_([episode.id, first.id]))
            )
        )
        assert {row.event_code for row in rows} >= {
            EventCode.CMAM_EPISODE_OPENED.value,
            EventCode.CMAM_COMPONENT_ENROLLMENT_STARTED.value,
        }
        assert all(row.category == "cmam" for row in rows)
        assert all("patient name" not in str(row.details).lower() for row in rows)
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                await db.execute(
                    update(CmamEpisode)
                    .where(CmamEpisode.id == episode.id)
                    .values(
                        closed_on=OPENED - timedelta(days=1),
                        closed_by_user_id=w.admin.id,
                    )
                )


async def test_stage7_migration_roundtrip_preserves_immutable_cmam_audit(world):
    w = world
    migration = stage7_migration()
    assert migration.down_revision == "6f04c13a9e28"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_components)
        await connection.run_sync(migration.seed_components)
    patient = await make_patient(w)
    async with w.env.database.session_factory() as db, db.begin():
        episode = await CmamService(db).open_episode(
            UUID(patient["id"]), OPENED, UUID(w.nodes["af"]["id"]), w.admin.id
        )
        enrollment = await CmamService(db).start_component_enrollment(
            episode.id, "supplementary_feeding", UUID(w.nodes["af"]["id"]), OPENED, w.admin.id
        )
        saved_audits = set(
            await db.scalars(
                select(AuditEvent.id).where(AuditEvent.resource_id.in_([episode.id, enrollment.id]))
            )
        )
    await w.env.migrate("6f04c13a9e28", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('programme_components')"))
        assert not await db.scalar(text("SELECT to_regclass('cmam_episodes')"))
        assert not await db.scalar(text("SELECT to_regclass('component_enrollments')"))
        events = list(await db.scalars(select(AuditEvent).where(AuditEvent.id.in_(saved_audits))))
        assert {event.id for event in events} == saved_audits
        assert all(event.category == "cmam" for event in events)
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(ProgrammeComponent)) == 3
        assert {
            event.id
            for event in await db.scalars(select(AuditEvent).where(AuditEvent.id.in_(saved_audits)))
        } == saved_audits
    async with w.env.database.engine.begin() as connection:

        def check(sync):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync
            command.check(config)
            inspector = inspect(sync)
            assert len(inspector.get_indexes("cmam_episodes")) == 3
            assert len(inspector.get_indexes("component_enrollments")) == 4

        await connection.run_sync(check)


async def test_component_seed_collision_is_refused_without_overwrite(world):
    migration = stage7_migration()
    async with world.env.database.session_factory() as db, db.begin():
        code = "supplementary_feeding"
        await db.execute(
            delete(ProgrammeComponent).where(ProgrammeComponent.id == COMPONENT_IDS[code])
        )
        conflict = ProgrammeComponent(
            id=uuid4(),
            code=code,
            name="User managed conflicting value",
            description="must remain untouched",
            is_system=False,
            is_active=False,
        )
        db.add(conflict)
        await db.flush()
        conflict_id = conflict.id
    with pytest.raises(RuntimeError, match="conflicts with existing data"):
        async with world.env.database.engine.begin() as connection:
            await connection.run_sync(migration.seed_components)
    async with world.env.database.session_factory() as db, db.begin():
        saved = await db.get(ProgrammeComponent, conflict_id)
        assert saved.name == "User managed conflicting value"
        assert not saved.is_system and not saved.is_active
        assert await db.scalar(select(func.count()).select_from(ProgrammeComponent)) == 3
