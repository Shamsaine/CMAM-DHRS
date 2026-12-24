import asyncio
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session
from test_locations import grant, login, role

from cmam_dhrs.modules.access.models import Permission, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.models import SfpAdmission

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
SFP = "/api/v1/sfp/admissions"
PATIENTS = "/api/v1/patients"
ADMISSION_DATE = date(2025, 2, 3)
CREATE_READ = ["patients.read", "sfp.admissions.create", "sfp.admissions.read"]


async def allow_sfp(world, *, user=None, node="af", permissions=None, code="sfp_worker"):
    await role(world, code=code, permissions=permissions or CREATE_READ)
    await grant(world, code=code, node=node, user=user or world.worker.id)


async def patient(world, *, name="Sfp Child", node="af", caregiver=False, dob="2020-02-29"):
    first, _, last = name.partition(" ")
    body = {
        "first_name": first,
        "last_name": last or "Patient",
        "date_of_birth": dob,
        "registration_location_id": world.nodes[node]["id"],
    }
    if caregiver:
        body["primary_caregiver"] = {
            "first_name": "Sfp",
            "last_name": "Caregiver",
            "phone_number": "+234 801 000 0000",
        }
    response = await world.env.client.post(PATIENTS, headers=world.headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def admission_body(world, patient_id, **changes):
    body = {
        "patient_id": patient_id,
        "service_location_id": world.nodes["af"]["id"],
        "admission_date": ADMISSION_DATE.isoformat(),
        "entry_category_code": "direct_new_admission",
        "sfp_registration_number": "LOCAL-74/3",
        "age_at_admission": "4 years (recorded on source card)",
        "weight_kg": "12.375",
        "height_cm": "93.40",
        "muac_mm": 118,
        "wfh_value": "-2.250",
        "wfh_reference_standard": "who_z_score",
        "community": "North Ridge",
        "community_leader_name": "Leader One",
    }
    body.update(changes)
    return body


def stage8_migration():
    path = Path("alembic/versions/8b2d7f4a1c60_sfp_enrollment_admission.py")
    spec = importlib.util.spec_from_file_location("stage8_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def test_create_existing_patient_admission_persists_source_fields_and_audit(world):
    w = world
    await allow_sfp(w)
    existing = await patient(w, caregiver=True)
    link_id = existing["caregivers"][0]["id"]
    response = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, existing["id"], caregiver_relationship_id=link_id),
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["patient"]["id"] == existing["id"]
    assert result["patient"]["date_of_birth"] == "2020-02-29"
    assert result["age_at_admission"] == "4 years (recorded on source card)"
    assert result["admission_date"] == ADMISSION_DATE.isoformat()
    assert result["entry_category_code"] == "direct_new_admission"
    assert result["weight_kg"] == "12.375"
    assert result["height_cm"] == "93.40"
    assert result["muac_mm"] == 118
    assert result["wfh_value"] == "-2.250"
    assert result["wfh_reference_standard"] == "who_z_score"
    assert result["community"] == "North Ridge"
    assert result["component_enrollment"]["component_code"] == "supplementary_feeding"
    assert result["component_enrollment"]["service_location"]["id"] == w.nodes["af"]["id"]
    assert result["episode"]["status"] == "open"
    assert result["caregiver"]["caregiver"]["id"] == existing["caregivers"][0]["caregiver"]["id"]
    assert result["registration_number_duplicate_warning"] is False
    correction_denied = await w.env.client.patch(
        SFP + "/" + result["id"],
        headers=w.worker_headers,
        json={"community": "Unauthorized change"},
    )
    assert correction_denied.status_code == 403

    listed = await w.env.client.get(
        SFP,
        headers=w.worker_headers,
        params={"patient_id": existing["id"], "admission_date_from": ADMISSION_DATE.isoformat()},
    )
    assert listed.status_code == 200 and listed.json()["total"] == 1
    detail = await w.env.client.get(SFP + "/" + result["id"], headers=w.worker_headers)
    assert detail.status_code == 200 and detail.json()["id"] == result["id"]
    categories = await w.env.client.get(
        "/api/v1/reference-data/sets/sfp_entry_category/values", headers=w.worker_headers
    )
    assert categories.status_code == 200
    assert {row["code"] for row in categories.json()["items"]} == {
        "direct_new_admission",
        "referral_from_inpatient_or_outpatient_care",
        "referral_from_other_sfp_site",
        "readmission_after_defaulting",
    }
    async with w.env.database.session_factory() as db, db.begin():
        row = await db.get(SfpAdmission, UUID(result["id"]))
        enrollment = await db.get(ComponentEnrollment, row.component_enrollment_id)
        episode = await db.get(CmamEpisode, enrollment.episode_id)
        saved_patient = await db.get(Patient, episode.patient_id)
        assert saved_patient.date_of_birth.isoformat() == "2020-02-29"
        assert row.sfp_registration_number == "LOCAL-74/3"
        assert (
            row.weight_kg == Decimal("12.375")
            and row.height_cm == Decimal("93.40")
            and row.muac_mm == 118
        )
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_ADMISSION_CREATED.value,
                    AuditEvent.resource_id == row.id,
                )
            )
        )
        assert len(events) == 1
        assert events[0].category == "sfp" and events[0].actor_user_id == w.worker.id
        assert events[0].location_id == UUID(w.nodes["af"]["id"])
        assert events[0].details["entry_category_code"] == "direct_new_admission"
        assert not {"weight_kg", "height_cm", "muac_mm", "wfh_value", "age_at_admission"} & set(
            events[0].details
        )


async def test_permissions_and_cross_location_patient_and_admission_visibility(world):
    w = world
    existing = await patient(w, name="Scoped Child", node="af")
    await allow_sfp(w)
    created = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, existing["id"])
    )
    assert created.status_code == 201, created.text

    await allow_sfp(
        w,
        user=w.other.id,
        node="bf",
        permissions=["patients.read", "sfp.admissions.read"],
        code="sfp_remote_reader",
    )
    other_headers = await login(w.env, w.other.email)
    hidden = await w.env.client.get(SFP + "/" + created.json()["id"], headers=other_headers)
    assert hidden.status_code == 404
    page = await w.env.client.get(SFP, headers=other_headers)
    assert page.status_code == 200 and page.json()["total"] == 0

    no_permission = await w.env.client.post(
        SFP, headers=other_headers, json=admission_body(w, existing["id"])
    )
    assert no_permission.status_code == 403


async def test_admission_requires_scoped_permissions_and_active_location_and_component(world):
    w = world
    existing = await patient(w, name="Inactive Child")
    body = admission_body(w, existing["id"])
    response = await w.env.client.post(SFP, headers=w.worker_headers, json=body)
    assert response.status_code == 403

    await allow_sfp(w)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(Location).where(Location.id == UUID(w.nodes["af"]["id"])).values(is_active=False)
        )
    inactive_location = await w.env.client.post(SFP, headers=w.worker_headers, json=body)
    assert inactive_location.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(Location).where(Location.id == UUID(w.nodes["af"]["id"])).values(is_active=True)
        )
        await db.execute(
            update(ProgrammeComponent)
            .where(ProgrammeComponent.code == "supplementary_feeding")
            .values(is_active=False)
        )
    inactive_component = await w.env.client.post(SFP, headers=w.worker_headers, json=body)
    assert inactive_component.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(CmamEpisode)) == 0
        assert await db.scalar(select(func.count()).select_from(ComponentEnrollment)) == 0
        assert await db.scalar(select(func.count()).select_from(SfpAdmission)) == 0


async def test_measurement_validation_caregiver_patient_match_and_no_threshold_rules(world):
    w = world
    await allow_sfp(w)
    first = await patient(w, name="First Child", caregiver=True)
    second = await patient(w, name="Second Child", dob="2021-01-01")
    first_link = first["caregivers"][0]["id"]

    wrong_caregiver = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, second["id"], caregiver_relationship_id=first_link),
    )
    assert wrong_caregiver.status_code == 400
    bad_measurement = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, second["id"], weight_kg="-0.001"),
    )
    assert bad_measurement.status_code == 422
    bad_wfh = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, second["id"], wfh_reference_standard=None),
    )
    assert bad_wfh.status_code == 422

    # Zero and out-of-policy measurements are structurally stored; no clinical cutoff is applied.
    admitted = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(
            w,
            second["id"],
            weight_kg="0",
            height_cm="0",
            muac_mm=0,
            wfh_value="0",
            wfh_reference_standard="nchs_percent_median",
        ),
    )
    assert admitted.status_code == 201, admitted.text
    assert admitted.json()["wfh_reference_standard"] == "nchs_percent_median"


async def test_registration_number_warning_history_correction_and_no_identity_update(
    world, monkeypatch
):
    w = world
    await allow_sfp(
        w,
        permissions=CREATE_READ + ["sfp.admissions.correct"],
    )
    first_patient = await patient(w, name="History Child")
    first = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, first_patient["id"]),
    )
    assert first.status_code == 201, first.text
    second_patient = await patient(w, name="Number Reuse Child")
    second = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, second_patient["id"]),
    )
    assert second.status_code == 201, second.text
    assert second.json()["registration_number_duplicate_warning"] is True

    corrected = await w.env.client.patch(
        SFP + "/" + first.json()["id"],
        headers=w.worker_headers,
        json={
            "community": "Corrected community",
            "entry_category_code": "referral_from_other_sfp_site",
        },
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["community"] == "Corrected community"
    assert corrected.json()["patient"]["first_name"] == "History"
    identity_patch = await w.env.client.patch(
        SFP + "/" + first.json()["id"],
        headers=w.worker_headers,
        json={"patient_id": str(uuid4())},
    )
    assert identity_patch.status_code == 422
    patient_update = await w.env.client.patch(
        PATIENTS + "/" + first_patient["id"],
        headers=w.worker_headers,
        json={"first_name": "Changed"},
    )
    assert patient_update.status_code == 403
    async with w.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(
            ComponentEnrollment, UUID(first.json()["component_enrollment"]["id"])
        )
        await CmamService(db).end_component_enrollment(enrollment.id, date(2025, 2, 10), w.admin.id)
    readmission_body = admission_body(
        w,
        first_patient["id"],
        admission_date="2025-02-12",
        entry_category_code="readmission_after_defaulting",
    )
    readmission = await w.env.client.post(SFP, headers=w.worker_headers, json=readmission_body)
    assert readmission.status_code == 201, readmission.text
    assert readmission.json()["id"] != first.json()["id"]
    assert readmission.json()["entry_category_code"] == "readmission_after_defaulting"
    old = await w.env.client.get(SFP + "/" + first.json()["id"], headers=w.worker_headers)
    assert old.status_code == 200 and old.json()["community"] == "Corrected community"
    async with w.env.database.session_factory() as db, db.begin():
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_ADMISSION_CORRECTED.value,
                    AuditEvent.resource_id == UUID(first.json()["id"]),
                )
            )
        )
        assert len(events) == 1
        assert "community" in events[0].details["changed_fields"]
        assert events[0].details["entry_category_before"] == "direct_new_admission"
        assert events[0].details["entry_category_after"] == "referral_from_other_sfp_site"

    original = AuditService.record_event

    async def fail_correction(self, event_code, **kwargs):
        if event_code == EventCode.SFP_ADMISSION_CORRECTED:
            raise RuntimeError("synthetic SFP correction audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_correction)
    failed_correction = await w.env.client.patch(
        SFP + "/" + first.json()["id"],
        headers=w.worker_headers,
        json={"community": "Uncommitted correction"},
    )
    assert failed_correction.status_code == 500
    after_rollback = await w.env.client.get(
        SFP + "/" + first.json()["id"], headers=w.worker_headers
    )
    assert after_rollback.status_code == 200
    assert after_rollback.json()["community"] == "Corrected community"


async def test_concurrent_requests_create_only_one_active_sfp_enrollment(world):
    w = world
    await allow_sfp(w)
    existing = await patient(w, name="Concurrent Admission")
    body = admission_body(w, existing["id"])

    async def create():
        return await w.env.client.post(SFP, headers=w.worker_headers, json=body)

    first, second = await asyncio.gather(create(), create())
    assert sorted([first.status_code, second.status_code]) == [201, 409]
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpAdmission)) == 1
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentEnrollment)
                .where(ComponentEnrollment.ended_on.is_(None))
            )
            == 1
        )


@pytest.mark.parametrize("failure", ["audit", "admission_flush"])
async def test_admission_failure_rolls_back_episode_enrollment_and_admission(
    world, monkeypatch, request, failure
):
    w = world
    await allow_sfp(w)
    existing = await patient(w, name=f"Rollback {failure}")

    if failure == "audit":
        original = AuditService.record_event

        async def fail_event(self, event_code, **kwargs):
            if event_code == EventCode.SFP_ADMISSION_CREATED:
                raise RuntimeError("synthetic SFP audit failure")
            return await original(self, event_code, **kwargs)

        monkeypatch.setattr(AuditService, "record_event", fail_event)
    else:
        from sqlalchemy import event

        def fail_sfp_flush(session, _flush_context, _instances):
            if any(isinstance(instance, SfpAdmission) for instance in session.new):
                raise RuntimeError("synthetic admission detail persistence failure")

        event.listen(Session, "before_flush", fail_sfp_flush)
        request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_sfp_flush))

    response = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, existing["id"])
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(CmamEpisode)
                .where(CmamEpisode.patient_id == UUID(existing["id"]))
            )
            == 0
        )
        assert await db.scalar(select(func.count()).select_from(SfpAdmission)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentEnrollment)
                .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                .where(CmamEpisode.patient_id == UUID(existing["id"]))
            )
            == 0
        )


async def test_stage8_migration_roundtrip_seeds_and_preserves_sfp_audit(world):
    w = world
    migration = stage8_migration()
    assert migration.revision == "8b2d7f4a1c60"
    assert migration.down_revision == "7a41c8d2e9f0"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_entry_categories)
        await connection.run_sync(migration.seed_entry_categories)
    async with w.env.database.session_factory() as db, db.begin():
        categories = list(
            await db.scalars(
                select(ReferenceValue)
                .join(ReferenceSet)
                .where(ReferenceSet.code == "sfp_entry_category")
                .order_by(ReferenceValue.sort_order)
            )
        )
        assert len(categories) == 4 and all(value.is_active for value in categories)
        assert "PROVISIONAL" in categories[0].description
        assert await db.scalar(select(func.count()).select_from(Permission)) == 53
        admin_permissions = await db.scalar(
            select(func.count())
            .select_from(RolePermission)
            .join(Permission)
            .where(Permission.code.like("sfp.admissions.%"))
        )
        assert admin_permissions == 3
        await AuditService(db).record_event(
            EventCode.SFP_ADMISSION_CREATED,
            actor_user_id=w.admin.id,
            resource_type="sfp_admission",
            resource_id=UUID(int=99),
            location_id=UUID(w.nodes["af"]["id"]),
            details={"entry_category_code": "direct_new_admission"},
        )
    await w.env.migrate("7a41c8d2e9f0", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('sfp_admissions')"))
        event = await db.scalar(
            select(AuditEvent).where(AuditEvent.event_code == EventCode.SFP_ADMISSION_CREATED.value)
        )
        assert event is not None and event.category == "sfp"
        await AuditService(db).record_event(
            EventCode.SFP_ADMISSION_CREATED,
            actor_user_id=w.admin.id,
            resource_type="sfp_admission",
            resource_id=UUID(int=100),
            location_id=UUID(w.nodes["af"]["id"]),
            details={"entry_category_code": "direct_new_admission"},
        )
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceValue)
                .join(ReferenceSet)
                .where(ReferenceSet.code == "sfp_entry_category")
            )
            == 4
        )
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "9d41f6b2c7e3"
