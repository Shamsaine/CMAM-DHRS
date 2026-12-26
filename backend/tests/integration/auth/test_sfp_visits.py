import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from test_locations import grant, login, role
from test_sfp import ADMISSION_DATE, CREATE_READ, SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.sfp.models import SfpAdmission, SfpFollowUpVisit

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
VISITS = "/api/v1/sfp/visits"
VISIT_PERMISSIONS = ["sfp.visits.read", "sfp.visits.create", "sfp.visits.correct"]


async def create_admission(world, *, person=None, admission_day=ADMISSION_DATE, name="Visit Child"):
    if not getattr(world, "sfp_visit_role_ready", False):
        await allow_sfp(world, permissions=CREATE_READ + VISIT_PERMISSIONS)
        world.sfp_visit_role_ready = True
    person = person or await patient(world, name=name)
    body = admission_body(world, person["id"], admission_date=admission_day.isoformat())
    response = await world.env.client.post(SFP, headers=world.worker_headers, json=body)
    assert response.status_code == 201, response.text
    return person, response.json()


def visit_body(visit_day, **changes):
    return {"visit_date": visit_day.isoformat(), **changes}


async def add_visit(world, admission, visit_day, *, expected=201, **changes):
    response = await world.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=world.worker_headers,
        json=visit_body(visit_day, **changes),
    )
    assert response.status_code == expected, response.text
    return response


async def test_visits_are_separate_historical_records_and_allow_unbounded_same_day_sessions(world):
    w = world
    _, admission = await create_admission(w)
    visit_day = date(2025, 2, 4)
    created = []
    for number in range(14):
        changes = {"muac_mm": 110 + number} if number % 2 else {"weight_kg": "12.500"}
        if number == 0:
            changes.update(wfh_value="-1.875", wfh_reference_standard="who_z_score")
        created.append((await add_visit(w, admission, visit_day, **changes)).json())
    history = await w.env.client.get(
        f"{SFP}/{admission['id']}/visits?page=1&page_size=20",
        headers=w.worker_headers,
    )
    assert history.status_code == 200, history.text
    page = history.json()
    assert page["total"] == 14 and len(page["items"]) == 14
    assert page["admission"]["id"] == admission["id"]
    assert page["admission"]["weight_kg"] == "12.375"
    assert page["admission"]["height_cm"] == "93.40"
    assert page["admission"]["muac_mm"] == 118
    assert page["admission"]["wfh_value"] == "-2.250"
    ordering = [(item["visit_date"], item["created_at"], item["id"]) for item in page["items"]]
    assert ordering == sorted(ordering)
    assert {item["id"] for item in page["items"]} == {item["id"] for item in created}
    assert page["items"][0]["wfh_reference_standard"] == "who_z_score"
    one_page = await w.env.client.get(
        f"{SFP}/{admission['id']}/visits?page=1&page_size=5&visit_date_from=2025-02-04"
        "&visit_date_to=2025-02-04",
        headers=w.worker_headers,
    )
    assert one_page.status_code == 200 and one_page.json()["total"] == 14
    assert len(one_page.json()["items"]) == 5
    second_page = await w.env.client.get(
        f"{SFP}/{admission['id']}/visits?page=2&page_size=5", headers=w.worker_headers
    )
    assert second_page.status_code == 200 and len(second_page.json()["items"]) == 5
    individual = await w.env.client.get(VISITS + "/" + created[0]["id"], headers=w.worker_headers)
    assert individual.status_code == 200
    assert individual.json()["admission"]["id"] == admission["id"]
    assert individual.json()["created_at"] != individual.json()["visit_date"]
    current_baseline = await w.env.client.get(SFP + "/" + admission["id"], headers=w.worker_headers)
    assert current_baseline.status_code == 200
    assert current_baseline.json()["weight_kg"] == "12.375"
    assert current_baseline.json()["wfh_value"] == "-2.250"
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(ComponentEnrollment)) == 1
        assert await db.scalar(select(func.count()).where(CmamEpisode.closed_on.is_not(None))) == 0


async def test_measurements_are_optional_but_validate_units_dates_and_wfh_pair(world):
    w = world
    _, admission = await create_admission(w)
    day = date(2025, 2, 4)
    assert (await add_visit(w, admission, day)).json()["weight_kg"] is None
    for payload in [
        visit_body(date.today(), weight_kg="-0.001"),
        visit_body(day, height_cm="-0.01"),
        visit_body(day, muac_mm=-1),
        visit_body(day, weight_kg="NaN"),
        visit_body(day, height_cm="Infinity"),
        visit_body(day, wfh_value="-1.0"),
        visit_body(day, wfh_reference_standard="who_z_score"),
        visit_body(day, wfh_value="-1.0", wfh_reference_standard="nchs_percent_median"),
    ]:
        response = await w.env.client.post(
            f"{SFP}/{admission['id']}/visits", headers=w.worker_headers, json=payload
        )
        assert response.status_code == 422, response.text
    before_admission = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json=visit_body(date(2025, 2, 2), weight_kg="12.250"),
    )
    assert before_admission.status_code == 400
    future = date.max
    future_response = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json=visit_body(future),
    )
    assert future_response.status_code == 400
    valid = await add_visit(
        w,
        admission,
        day,
        weight_kg="12.340",
        height_cm="94.25",
        muac_mm=117,
        wfh_value="-2.5",
        wfh_reference_standard="who_z_score",
    )
    assert valid.json()["weight_kg"] == "12.340"
    assert valid.json()["height_cm"] == "94.25"
    assert valid.json()["muac_mm"] == 117
    assert Decimal(valid.json()["wfh_value"]) == Decimal("-2.500")


async def test_patient_admission_histories_do_not_mix_and_ended_enrollment_stays_readable(world):
    w = world
    person, first = await create_admission(w)
    first_visit = (await add_visit(w, first, date(2025, 2, 4))).json()
    enrollment_id = first["component_enrollment"]["id"]
    async with w.env.database.session_factory() as db, db.begin():
        await CmamService(db).end_component_enrollment(
            UUID(enrollment_id), date(2025, 2, 10), w.admin.id
        )
    rejected = await add_visit(w, first, date(2025, 2, 11), expected=409)
    assert rejected.json()["error"]["code"] == "SFP_VISIT_ENROLLMENT_ENDED"
    first_history = await w.env.client.get(f"{SFP}/{first['id']}/visits", headers=w.worker_headers)
    assert first_history.status_code == 200
    assert [item["id"] for item in first_history.json()["items"]] == [first_visit["id"]]
    second_body = admission_body(
        w,
        person["id"],
        admission_date="2025-02-12",
        entry_category_code="readmission_after_defaulting",
    )
    second_response = await w.env.client.post(SFP, headers=w.worker_headers, json=second_body)
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()
    second_visit = (await add_visit(w, second, date(2025, 2, 13))).json()
    for admission, expected_id in [(first, first_visit["id"]), (second, second_visit["id"])]:
        response = await w.env.client.get(
            f"{SFP}/{admission['id']}/visits", headers=w.worker_headers
        )
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [expected_id]


async def test_visit_permissions_patient_and_location_scope_and_input_spoofing(
    world, account_factory
):
    w = world
    _, admission = await create_admission(w)
    visit = (await add_visit(w, admission, date(2025, 2, 4))).json()
    guessed = VISITS + "/" + visit["id"]
    assert (await w.env.client.get(guessed, headers=w.worker_headers)).status_code == 200
    unassigned_headers = await login(w.env, w.other.email)
    no_permission = await w.env.client.get(guessed, headers=unassigned_headers)
    assert no_permission.status_code == 403
    await role(w, code="visit_read_only", permissions=["patients.read", "sfp.visits.read"])
    await grant(w, code="visit_read_only", node="af", user=w.other.id)
    reader_headers = await login(w.env, w.other.email)
    no_correct = await w.env.client.patch(
        guessed,
        headers=reader_headers,
        json={"expected_updated_at": visit["updated_at"], "remarks": "Not allowed"},
    )
    assert no_correct.status_code == 403
    remote = await account_factory("remote@example.com")
    await role(w, code="remote_visit_reader", permissions=["patients.read", "sfp.visits.read"])
    await grant(w, code="remote_visit_reader", node="bf", user=remote.id)
    other_headers = await login(w.env, remote.email)
    assert (await w.env.client.get(guessed, headers=other_headers)).status_code == 404
    remote_list = await w.env.client.get(f"{SFP}/{admission['id']}/visits", headers=other_headers)
    assert remote_list.status_code == 404
    denied_create = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=other_headers,
        json=visit_body(date(2025, 2, 5)),
    )
    assert denied_create.status_code == 403
    spoof = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json=visit_body(
            date(2025, 2, 5), patient_id=str(uuid4()), service_location_id=w.nodes["bf"]["id"]
        ),
    )
    assert spoof.status_code == 422


async def test_unknown_admissions_and_non_sfp_enrollments_cannot_receive_visits(world):
    w = world
    _, admission = await create_admission(w)
    unknown = await w.env.client.post(
        f"{SFP}/{uuid4()}/visits",
        headers=w.worker_headers,
        json=visit_body(date(2025, 2, 4)),
    )
    assert unknown.status_code == 404
    async with w.env.database.session_factory() as db, db.begin():
        wrong_component_id = await db.scalar(
            select(ProgrammeComponent.id).where(ProgrammeComponent.code == "outpatient_care")
        )
        await db.execute(
            update(ComponentEnrollment)
            .where(ComponentEnrollment.id == UUID(admission["component_enrollment"]["id"]))
            .values(component_id=wrong_component_id)
        )
    invalid_link = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json=visit_body(date(2025, 2, 4)),
    )
    assert invalid_link.status_code == 404
    history = await w.env.client.get(f"{SFP}/{admission['id']}/visits", headers=w.worker_headers)
    assert history.status_code == 404


async def test_visit_foreign_key_rejects_a_nonexistent_admission(world):
    w = world
    _, _ = await create_admission(w)
    async with w.env.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            async with db.begin():
                db.add(
                    SfpFollowUpVisit(
                        sfp_admission_id=uuid4(),
                        visit_date=date(2025, 2, 4),
                    )
                )
                await db.flush()


async def test_corrections_use_version_check_preserve_baseline_and_are_audited(world):
    w = world
    _, admission = await create_admission(w)
    old_values = ["12.500", "94.20", "117", "1.875", "who_z_score", "Initial note"]
    new_values = [
        "13.001",
        "95.30",
        "121",
        "87.250",
        "nchs_percent_median",
        "Private corrected note",
    ]
    visit = (
        await add_visit(
            w,
            admission,
            date(2025, 2, 4),
            remarks=old_values[5],
            weight_kg=old_values[0],
            height_cm=old_values[1],
            muac_mm=int(old_values[2]),
            wfh_value=old_values[3],
            wfh_reference_standard=old_values[4],
        )
    ).json()
    corrected = await w.env.client.patch(
        VISITS + "/" + visit["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": visit["updated_at"],
            "weight_kg": "13.001",
            "height_cm": new_values[1],
            "muac_mm": int(new_values[2]),
            "wfh_value": new_values[3],
            "wfh_reference_standard": new_values[4],
            "remarks": new_values[5],
            "visit_date": "2025-02-05",
        },
    )
    assert corrected.status_code == 200, corrected.text
    result = corrected.json()
    assert result["weight_kg"] == new_values[0] and result["remarks"] == new_values[5]
    assert result["height_cm"] == new_values[1] and result["muac_mm"] == int(new_values[2])
    assert result["wfh_value"] == new_values[3]
    assert result["visit_date"] == "2025-02-05"
    assert result["admission"]["id"] == admission["id"]
    stale = await w.env.client.patch(
        VISITS + "/" + visit["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": visit["updated_at"], "remarks": "Stale overwrite"},
    )
    assert stale.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        event = await db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CORRECTED.value,
                AuditEvent.resource_id == UUID(visit["id"]),
            )
        )
        assert event is not None
        assert event.location_id == UUID(w.nodes["af"]["id"])
        assert event.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CORRECTED.value
        assert event.actor_user_id == w.worker.id
        assert event.details["sfp_follow_up_visit_id"] == visit["id"]
        assert event.details["sfp_admission_id"] == admission["id"]
        assert event.details["patient_id"] == admission["patient"]["id"]
        assert event.details["visit_date"] == "2025-02-05"
        assert event.details["changed_fields"] == [
            "height_cm",
            "muac_mm",
            "remarks",
            "visit_date",
            "weight_kg",
            "wfh_reference_standard",
            "wfh_value",
        ]

        # The identifiers are asserted exactly above. Scan every other value: a random UUID can
        # contain digits such as "117", which is not a leaked measurement.
        def without_identifiers(value):
            if isinstance(value, dict):
                return {key: without_identifiers(item) for key, item in value.items()}
            if isinstance(value, list):
                return [without_identifiers(item) for item in value]
            if isinstance(value, str):
                try:
                    UUID(value)
                except ValueError:
                    return value
                return "<identifier>"
            return value

        serialized = json.dumps(without_identifiers(event.details), sort_keys=True)
        for value in old_values + new_values:
            assert value not in serialized
        assert "changed_values" not in event.details
    admission_detail = await w.env.client.get(SFP + "/" + admission["id"], headers=w.worker_headers)
    assert admission_detail.json()["weight_kg"] == "12.375"
    assert admission_detail.json()["height_cm"] == "93.40"
    assert admission_detail.json()["wfh_value"] == "-2.250"


async def test_visit_creation_audit_metadata_excludes_all_observation_values(world):
    w = world
    _, admission = await create_admission(w)
    values = ["12.731", "96.42", "123", "-1.437", "who_z_score", "Private visit note"]
    visit = (
        await add_visit(
            w,
            admission,
            date(2025, 2, 4),
            weight_kg=values[0],
            height_cm=values[1],
            muac_mm=int(values[2]),
            wfh_value=values[3],
            wfh_reference_standard=values[4],
            remarks=values[5],
        )
    ).json()
    async with w.env.database.session_factory() as db, db.begin():
        audit = await db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CREATED.value,
                AuditEvent.resource_id == UUID(visit["id"]),
            )
        )
        assert audit is not None
        assert audit.actor_user_id == w.worker.id
        assert audit.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CREATED.value
        assert audit.details["sfp_follow_up_visit_id"] == visit["id"]
        assert audit.details["sfp_admission_id"] == admission["id"]
        assert audit.details["patient_id"] == admission["patient"]["id"]
        assert audit.details["visit_date"] == "2025-02-04"
        serialized = json.dumps(audit.details, sort_keys=True)
        for value in values:
            assert value not in serialized


async def test_audit_or_visit_persistence_failure_rolls_back_without_partial_audit(
    world, monkeypatch
):
    w = world
    _, admission = await create_admission(w)
    original = AuditService.record_event

    async def fail_visit_audit(self, event_code, **kwargs):
        if event_code == EventCode.SFP_FOLLOW_UP_VISIT_CREATED:
            raise RuntimeError("synthetic visit audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_visit_audit)
    failed = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json=visit_body(date(2025, 2, 4), remarks="rolled back"),
    )
    assert failed.status_code == 500
    monkeypatch.setattr(AuditService, "record_event", original)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpFollowUpVisit)) == 0
        assert (
            await db.scalar(
                select(func.count()).where(
                    AuditEvent.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CREATED.value
                )
            )
            == 0
        )

    def fail_visit_persistence(mapper, connection, target):
        raise RuntimeError("synthetic follow-up persistence failure")

    event.listen(SfpFollowUpVisit, "before_insert", fail_visit_persistence)
    try:
        failed_persistence = await w.env.client.post(
            f"{SFP}/{admission['id']}/visits",
            headers=w.worker_headers,
            json=visit_body(date(2025, 2, 4)),
        )
    finally:
        event.remove(SfpFollowUpVisit, "before_insert", fail_visit_persistence)
    assert failed_persistence.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpFollowUpVisit)) == 0
        assert (
            await db.scalar(
                select(func.count()).where(
                    AuditEvent.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CREATED.value
                )
            )
            == 0
        )

    created = (await add_visit(w, admission, date(2025, 2, 4), weight_kg="12.500")).json()

    async def fail_correction_audit(self, event_code, **kwargs):
        if event_code == EventCode.SFP_FOLLOW_UP_VISIT_CORRECTED:
            raise RuntimeError("synthetic correction audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_correction_audit)
    failed_correction = await w.env.client.patch(
        VISITS + "/" + created["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "weight_kg": "13.500"},
    )
    assert failed_correction.status_code == 500
    monkeypatch.setattr(AuditService, "record_event", original)
    async with w.env.database.session_factory() as db, db.begin():
        saved = await db.get(SfpFollowUpVisit, UUID(created["id"]))
        assert saved.weight_kg == Decimal("12.500")
        assert (
            await db.scalar(
                select(func.count()).where(
                    AuditEvent.event_code == EventCode.SFP_FOLLOW_UP_VISIT_CORRECTED.value
                )
            )
            == 0
        )


def stage9_migration():
    path = Path("alembic/versions/2c9f7e4b6a10_sfp_follow_up_visits.py")
    spec = importlib.util.spec_from_file_location("stage9_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def test_stage9_migration_roundtrip_preserves_stage8_admission_and_permission_scope(world):
    w = world
    _, admission = await create_admission(w)
    migration = stage9_migration()
    assert migration.revision == "2c9f7e4b6a10"
    assert migration.down_revision == "8b2d7f4a1c60"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_permissions)
        await connection.run_sync(migration.seed_permissions)
    await w.env.migrate("8b2d7f4a1c60", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('sfp_follow_up_visits')"))
        assert await db.get(SfpAdmission, UUID(admission["id"])) is not None
        assert await db.scalar(select(func.count()).select_from(Permission)) == 21
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.get(SfpAdmission, UUID(admission["id"])) is not None
        assert await db.scalar(select(func.count()).select_from(Permission)) == 58
        grants = list(
            await db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .join(Role, Role.id == RolePermission.role_id)
                .where(Permission.code.like("sfp.visits.%"), Role.code == "system_administrator")
            )
        )
        assert set(grants) == set(migration.PERMISSIONS)
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "e3a8c51f7d29"
    async with w.env.database.engine.begin() as connection:

        def check_schema(sync_connection):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync_connection
            command.check(config)
            indexes = {
                index["name"]
                for index in inspect(sync_connection).get_indexes("sfp_follow_up_visits")
            }
            assert indexes == {"ix_sfp_follow_up_visits_admission_date"}

        await connection.run_sync(check_schema)


async def test_stage9_downgrade_refuses_to_drop_real_visit_history(world):
    w = world
    _, admission = await create_admission(w)
    visit = (await add_visit(w, admission, date(2025, 2, 4))).json()
    with pytest.raises(RuntimeError, match="follow-up visit history exists"):
        await w.env.migrate("8b2d7f4a1c60", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.get(SfpFollowUpVisit, UUID(visit["id"])) is not None
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "e3a8c51f7d29"
