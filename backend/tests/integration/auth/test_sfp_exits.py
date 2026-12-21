import asyncio
import importlib.util
import json
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from test_locations import grant, login, role
from test_sfp import CREATE_READ, SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.models import (
    SfpAdmission,
    SfpExitRecord,
    SfpFollowUpVisit,
    SfpInterventionRecord,
    SfpRationIssue,
)

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
EXITS = "/api/v1/sfp/exits"
EXIT_PERMISSIONS = ["sfp.exits.read", "sfp.exits.create", "sfp.exits.correct"]
HISTORY_PERMISSIONS = [
    "sfp.visits.read",
    "sfp.visits.create",
    "sfp.interventions.read",
    "sfp.interventions.create",
    "sfp.rations.read",
    "sfp.rations.create",
]


async def admission_with_exit_permissions(world, *, permissions=None):
    await allow_sfp(world, permissions=CREATE_READ + EXIT_PERMISSIONS + (permissions or []))
    child = await patient(world, name="Stage Eleven Child")
    response = await world.env.client.post(
        SFP, headers=world.worker_headers, json=admission_body(world, child["id"])
    )
    assert response.status_code == 201, response.text
    return response.json()


def exit_body(**changes):
    return {
        "exit_category_code": "cured",
        "exit_date": "2025-02-14",
        "discharge_weight_kg": "13.125",
        "discharge_height_cm": "94.50",
        "discharge_muac_mm": 121,
        "discharge_wfh_value": "-1.125",
        "discharge_wfh_reference_standard": "who_z_score",
        "length_of_stay_days": 11,
        **changes,
    }


async def create_exit(world, admission, *, expected=201, **changes):
    response = await world.env.client.post(
        f"{SFP}/{admission['id']}/exit",
        headers=world.worker_headers,
        json=exit_body(**changes),
    )
    assert response.status_code == expected, response.text
    return response


async def test_exit_closes_only_linked_sfp_and_history_stays_available(world):
    w = world
    admission = await admission_with_exit_permissions(w, permissions=HISTORY_PERMISSIONS)
    visit = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-02-08", "weight_kg": "12.600"},
    )
    intervention = await w.env.client.post(
        f"{SFP}/{admission['id']}/interventions",
        headers=w.worker_headers,
        json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-08"},
    )
    ration = await w.env.client.post(
        f"{SFP}/{admission['id']}/ration-issues",
        headers=w.worker_headers,
        json={
            "distribution_date": "2025-02-08",
            "ration_type": "Fortified blended food",
            "quantity": "5.000",
            "quantity_unit": "kg",
        },
    )
    assert (visit.status_code, intervention.status_code, ration.status_code) == (201, 201, 201)

    async with w.env.database.session_factory() as db, db.begin():
        admission_row = await db.get(SfpAdmission, UUID(admission["id"]))
        linked = await db.get(ComponentEnrollment, admission_row.component_enrollment_id)
        episode = await db.get(CmamEpisode, linked.episode_id)
        unrelated = await CmamService(db).start_component_enrollment(
            episode.id,
            "outpatient_care",
            linked.service_location_id,
            date(2025, 2, 3),
            w.admin.id,
        )

    created = await create_exit(w, admission)
    result = created.json()
    assert result["exit_category_code"] == "cured"
    assert result["exit_date"] == "2025-02-14"
    assert result["discharge_weight_kg"] == "13.125"
    assert result["discharge_height_cm"] == "94.50"
    assert result["discharge_muac_mm"] == 121
    assert result["discharge_wfh_value"] == "-1.125"
    assert result["length_of_stay_days"] == 11
    assert result["admission"]["episode"]["status"] == "open"
    assert result["admission"]["component_enrollment"]["status"] == "ended"
    assert result["admission"]["component_enrollment"]["ended_on"] == "2025-02-14"

    by_admission = await w.env.client.get(f"{SFP}/{admission['id']}/exit", headers=w.worker_headers)
    detail = await w.env.client.get(f"{EXITS}/{result['id']}", headers=w.worker_headers)
    assert by_admission.status_code == detail.status_code == 200
    assert by_admission.json()["id"] == detail.json()["id"] == result["id"]
    await create_exit(w, admission, expected=409)

    blocked = [
        await w.env.client.post(
            f"{SFP}/{admission['id']}/visits",
            headers=w.worker_headers,
            json={"visit_date": "2025-02-15"},
        ),
        await w.env.client.post(
            f"{SFP}/{admission['id']}/interventions",
            headers=w.worker_headers,
            json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-15"},
        ),
        await w.env.client.post(
            f"{SFP}/{admission['id']}/ration-issues",
            headers=w.worker_headers,
            json={
                "distribution_date": "2025-02-15",
                "ration_type": "Fortified blended food",
                "quantity": "1.000",
                "quantity_unit": "kg",
            },
        ),
    ]
    assert [response.status_code for response in blocked] == [409, 409, 409]

    visits = await w.env.client.get(f"{SFP}/{admission['id']}/visits", headers=w.worker_headers)
    assert visits.status_code == 200 and visits.json()["total"] == 1

    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        sibling = await db.get(ComponentEnrollment, unrelated.id)
        episode = await db.get(CmamEpisode, linked.episode_id)
        assert linked.ended_on == date(2025, 2, 14)
        assert linked.ended_by_user_id == w.worker.id
        assert sibling.ended_on is None
        assert episode.closed_on is None
        assert await db.scalar(select(func.count()).select_from(SfpFollowUpVisit)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpInterventionRecord)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpRationIssue)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 1
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_EXIT_RECORDED.value,
                    AuditEvent.resource_id == UUID(result["id"]),
                )
            )
        )
        assert len(events) == 1 and events[0].actor_user_id == w.worker.id
        serialized = json.dumps(events[0].details, sort_keys=True)
        for secret in ("13.125", "94.50", "121", "-1.125", "cured", "who_z_score"):
            assert secret not in serialized
        assert not {
            "exit_category_code",
            "length_of_stay_days",
            "discharge_weight_kg",
            "discharge_height_cm",
            "discharge_muac_mm",
            "discharge_wfh_value",
            "discharge_wfh_reference_standard",
        } & set(events[0].details)
        assert events[0].details["exit_date"] == "2025-02-14"


async def test_exit_correction_syncs_effective_date_and_is_optimistic(world):
    w = world
    admission = await admission_with_exit_permissions(w)
    created = await create_exit(w, admission)
    initial = created.json()
    patch = {
        "expected_updated_at": initial["updated_at"],
        "exit_date": "2025-02-16",
        "exit_category_code": "referral",
        "length_of_stay_days": 12,
    }
    corrected = await w.env.client.patch(
        f"{EXITS}/{initial['id']}", headers=w.worker_headers, json=patch
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["exit_date"] == "2025-02-16"
    assert corrected.json()["exit_category_code"] == "referral"
    assert corrected.json()["length_of_stay_days"] == 12
    stale = await w.env.client.patch(
        f"{EXITS}/{initial['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": initial["updated_at"], "exit_date": "2025-02-17"},
    )
    assert stale.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        assert linked.ended_on == date(2025, 2, 16)
        assert linked.ended_by_user_id == w.worker.id
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_EXIT_CORRECTED.value,
                    AuditEvent.resource_id == UUID(initial["id"]),
                )
            )
        )
        assert len(events) == 1
        assert set(events[0].details["changed_fields"]) == {
            "exit_date",
            "exit_category",
            "length_of_stay_days",
        }
        serialized = json.dumps(events[0].details)
        assert all(value not in serialized for value in ("cured", "referral", "13.125"))
        assert not {
            "exit_category_code",
            "length_of_stay_days",
            "discharge_weight_kg",
            "discharge_height_cm",
            "discharge_muac_mm",
            "discharge_wfh_value",
            "discharge_wfh_reference_standard",
        } & set(events[0].details)
        lifecycle_events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code
                    == EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED.value,
                    AuditEvent.resource_id == linked.id,
                )
            )
        )
        assert len(lifecycle_events) == 1


async def test_exit_audit_failure_rolls_back_record_and_component_closure(world, monkeypatch):
    w = world
    admission = await admission_with_exit_permissions(w)
    original = AuditService.record_event

    async def fail_exit_audit(self, event_code, **kwargs):
        if event_code == EventCode.SFP_EXIT_RECORDED:
            raise RuntimeError("synthetic exit audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_exit_audit)
    response = await create_exit(w, admission, expected=500)
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        assert linked.ended_on is None and linked.ended_by_user_id is None
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 0
        assert (
            await db.scalar(
                select(func.count()).where(
                    AuditEvent.event_code == EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED.value
                )
            )
            == 0
        )


async def test_failed_lifecycle_close_rolls_back_new_exit(world, monkeypatch):
    w = world
    admission = await admission_with_exit_permissions(w)
    original = CmamService.end_component_enrollment

    async def fail_lifecycle(self, enrollment_id, ended_on, actor_user_id):
        raise RuntimeError("synthetic lifecycle close failure")

    monkeypatch.setattr(CmamService, "end_component_enrollment", fail_lifecycle)
    response = await create_exit(w, admission, expected=500)
    assert response.status_code == 500
    monkeypatch.setattr(CmamService, "end_component_enrollment", original)
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        assert linked.ended_on is None and linked.ended_by_user_id is None
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 0


async def test_already_ended_enrollment_without_exit_requires_reconciliation(world):
    w = world
    admission = await admission_with_exit_permissions(w)
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        await CmamService(db).end_component_enrollment(linked.id, date(2025, 2, 10), w.admin.id)
    response = await create_exit(w, admission, expected=409)
    assert response.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        assert linked.ended_on == date(2025, 2, 10)
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 0


async def test_exit_correction_audit_failure_rolls_back_both_effective_dates(world, monkeypatch):
    w = world
    admission = await admission_with_exit_permissions(w)
    created = await create_exit(w, admission)
    initial = created.json()
    original = AuditService.record_event

    async def fail_exit_audit(self, event_code, **kwargs):
        if event_code == EventCode.SFP_EXIT_CORRECTED:
            raise RuntimeError("synthetic exit correction audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_exit_audit)
    response = await w.env.client.patch(
        f"{EXITS}/{initial['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": initial["updated_at"], "exit_date": "2025-02-16"},
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        record = await db.get(SfpExitRecord, UUID(initial["id"]))
        assert linked.ended_on == date(2025, 2, 14)
        assert record.exit_date == date(2025, 2, 14)
        assert (
            await db.scalar(
                select(func.count()).where(
                    AuditEvent.event_code
                    == EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED.value
                )
            )
            == 0
        )


async def test_exit_input_validation_authorization_and_reference_values(world):
    w = world
    admission = await admission_with_exit_permissions(w)
    for invalid in [
        {"exit_category_code": "made_up"},
        {"exit_date": "2025-02-02"},
        {"exit_date": "2999-01-01"},
        {"discharge_weight_kg": "-1"},
        {"discharge_height_cm": "-1"},
        {"discharge_muac_mm": -1},
        {"discharge_weight_kg": "NaN"},
        {"discharge_wfh_value": "-1.5", "discharge_wfh_reference_standard": "nchs_percent_median"},
        {"discharge_wfh_value": "-1.5", "discharge_wfh_reference_standard": None},
        {"length_of_stay_days": -1},
        {"length_of_stay_days": 1.5},
        {"patient_id": str(UUID(int=123))},
        {"component_enrollment_id": str(UUID(int=124))},
    ]:
        assert (
            await create_exit(
                w,
                admission,
                expected=422 if invalid.keys() - {"exit_category_code", "exit_date"} else 400,
                **invalid,
            )
        ).status_code in {400, 422}

    await role(
        w,
        code="exit_reader",
        permissions=["patients.read", "sfp.admissions.read", "sfp.exits.read"],
    )
    await grant(w, code="exit_reader", node="bf", user=w.other.id)
    remote_headers = await login(w.env, w.other.email)
    created = await create_exit(w, admission)
    read = await w.env.client.get(f"{EXITS}/{created.json()['id']}", headers=remote_headers)
    assert read.status_code == 404
    no_permission = await w.env.client.post(
        f"{SFP}/{admission['id']}/exit",
        headers=remote_headers,
        json=exit_body(exit_category_code="died"),
    )
    assert no_permission.status_code == 403

    async with w.env.database.session_factory() as db, db.begin():
        category_codes = set(
            await db.scalars(
                select(ReferenceValue.code)
                .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                .where(ReferenceSet.code == "sfp_exit_category")
            )
        )
        assert category_codes == {"cured", "died", "defaulted", "non_recovered", "referral"}
        exit_permissions = list(
            await db.scalars(select(Permission.code).where(Permission.code.like("sfp.exits.%")))
        )
        assert set(exit_permissions) == set(EXIT_PERMISSIONS)


async def test_concurrent_exit_requests_create_one_record_and_end_once(world):
    w = world
    admission = await admission_with_exit_permissions(w)

    async def submit():
        return await w.env.client.post(
            f"{SFP}/{admission['id']}/exit",
            headers=w.worker_headers,
            json=exit_body(),
        )

    first, second = await asyncio.gather(submit(), submit())
    assert sorted([first.status_code, second.status_code]) == [201, 409]
    async with w.env.database.session_factory() as db, db.begin():
        linked = await db.get(ComponentEnrollment, UUID(admission["component_enrollment"]["id"]))
        assert linked.ended_on == date(2025, 2, 14)
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 1


def stage11_migration():
    path = Path("alembic/versions/6b18c3d9a542_sfp_exit_records.py")
    spec = importlib.util.spec_from_file_location("stage11_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def test_stage11_migration_repeat_seed_roundtrip_preserves_prior_records(world):
    w = world
    async with w.env.database.session_factory() as db, db.begin():
        grants = list(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.in_(EXIT_PERMISSIONS))
            )
        )
        assert {(role_code, permission_code) for role_code, permission_code in grants} == {
            ("system_administrator", permission_code) for permission_code in EXIT_PERMISSIONS
        }
    admission = await admission_with_exit_permissions(w, permissions=HISTORY_PERMISSIONS)
    visit = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-02-08", "weight_kg": "12.600"},
    )
    intervention = await w.env.client.post(
        f"{SFP}/{admission['id']}/interventions",
        headers=w.worker_headers,
        json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-08"},
    )
    ration = await w.env.client.post(
        f"{SFP}/{admission['id']}/ration-issues",
        headers=w.worker_headers,
        json={
            "distribution_date": "2025-02-08",
            "ration_type": "Fortified blended food",
            "quantity": "5.000",
            "quantity_unit": "kg",
        },
    )
    assert (visit.status_code, intervention.status_code, ration.status_code) == (201, 201, 201)
    migration = stage11_migration()
    assert migration.revision == "6b18c3d9a542"
    assert migration.down_revision == "4a9e6d1c7b32"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_exit_categories)
        await connection.run_sync(migration.seed_exit_categories)
        await connection.run_sync(migration.seed_permissions)
        await connection.run_sync(migration.seed_permissions)
    await w.env.migrate("4a9e6d1c7b32", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('sfp_exit_records')"))
        assert await db.get(SfpAdmission, UUID(admission["id"])) is not None
        assert await db.scalar(select(func.count()).select_from(SfpFollowUpVisit)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpInterventionRecord)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpRationIssue)) == 1
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(text("SELECT version_num FROM alembic_version"))
            == "5e7c2a91d4f3"  # current head after re-upgrade
        )
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 0
    async with w.env.database.engine.begin() as connection:

        def check_schema(sync_connection):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync_connection
            command.check(config)
            command.check(config)

        await connection.run_sync(check_schema)


async def test_each_source_form_exit_category_can_be_recorded(world):
    w = world
    await allow_sfp(w, permissions=CREATE_READ + EXIT_PERMISSIONS)
    names = ["Amina Cured", "Bello Died", "Chidi Defaulted", "Dayo Nonrecovered", "Emeka Referral"]
    codes = ["cured", "died", "defaulted", "non_recovered", "referral"]
    for index, (name, code) in enumerate(zip(names, codes, strict=True)):
        child = await patient(w, name=name, dob=f"2020-0{index + 1}-15")
        response = await w.env.client.post(
            SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
        )
        assert response.status_code == 201, response.text
        # Measurements and length of stay are optional and never derived.
        created = await create_exit(
            w,
            response.json(),
            exit_category_code=code,
            discharge_weight_kg=None,
            discharge_height_cm=None,
            discharge_muac_mm=None,
            discharge_wfh_value=None,
            discharge_wfh_reference_standard=None,
            length_of_stay_days=None,
        )
        result = created.json()
        assert result["exit_category_code"] == code
        assert result["length_of_stay_days"] is None
        assert result["discharge_wfh_value"] is None
        assert result["admission"]["component_enrollment"]["status"] == "ended"
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 5


async def test_history_stays_correctable_after_exit_and_linkage_is_protected(world):
    w = world
    correct = ["sfp.visits.correct", "sfp.interventions.correct", "sfp.rations.correct"]
    admission = await admission_with_exit_permissions(w, permissions=HISTORY_PERMISSIONS + correct)
    visit = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-02-08", "weight_kg": "12.600"},
    )
    intervention = await w.env.client.post(
        f"{SFP}/{admission['id']}/interventions",
        headers=w.worker_headers,
        json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-08"},
    )
    ration = await w.env.client.post(
        f"{SFP}/{admission['id']}/ration-issues",
        headers=w.worker_headers,
        json={
            "distribution_date": "2025-02-08",
            "ration_type": "Fortified blended food",
            "quantity": "5.000",
            "quantity_unit": "kg",
        },
    )
    assert (visit.status_code, intervention.status_code, ration.status_code) == (201, 201, 201)
    created = (await create_exit(w, admission)).json()

    corrections = [
        await w.env.client.patch(
            f"/api/v1/sfp/visits/{visit.json()['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": visit.json()["updated_at"], "weight_kg": "12.700"},
        ),
        await w.env.client.patch(
            f"/api/v1/sfp/interventions/{intervention.json()['id']}",
            headers=w.worker_headers,
            json={
                "expected_updated_at": intervention.json()["updated_at"],
                "occurred_on": "2025-02-09",
            },
        ),
        await w.env.client.patch(
            f"/api/v1/sfp/ration-issues/{ration.json()['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": ration.json()["updated_at"], "quantity": "4.500"},
        ),
    ]
    assert [response.status_code for response in corrections] == [200, 200, 200]

    for protected in [
        {"sfp_admission_id": str(UUID(int=7))},
        {"patient_id": str(UUID(int=8))},
        {"component_enrollment_id": str(UUID(int=9))},
        {"service_location_id": str(UUID(int=10))},
        {"ended_on": None},
    ]:
        rejected = await w.env.client.patch(
            f"{EXITS}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": created["updated_at"], **protected},
        )
        assert rejected.status_code == 422, rejected.text

    async with w.env.database.session_factory() as db, db.begin():
        admission_row = await db.get(SfpAdmission, UUID(admission["id"]))
        assert str(admission_row.weight_kg) == admission["weight_kg"]
        assert admission_row.muac_mm == admission["muac_mm"]
        record = await db.get(SfpExitRecord, UUID(created["id"]))
        assert record.sfp_admission_id == admission_row.id
        linked = await db.get(ComponentEnrollment, admission_row.component_enrollment_id)
        assert linked.ended_on == date(2025, 2, 14)
