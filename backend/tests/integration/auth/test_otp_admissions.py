"""Stage 12 OTP admissions, rewritten to the Nigerian card in Stage 15 (D6: legacy card removed)."""

import asyncio
import importlib.util
import json
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session
from test_locations import login
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.otp.models import OtpAdmission
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.models import SfpAdmission, SfpExitRecord

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
OTP = "/api/v1/otp/admissions"
OTP_PERMISSIONS = ["otp.admissions.read", "otp.admissions.create", "otp.admissions.correct"]
OTP_CREATE_READ = ["patients.read", "otp.admissions.create", "otp.admissions.read"]
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
HEAD = "9d41f6b2c7e3"
# Last revision that still knows the removed (Ethiopian) card: the Stage 15 Part A parent.
PRE_D6 = "5e7c2a91d4f3"
# The Stage 12 reference sets exist only below the Stage 15 Part A migration (removed with D6).
STAGE12_REFERENCE_SETS = {
    "otp_admission_type": {"new_case", "relapse", "returned_defaulter"},
    "otp_admission_route": {
        "from_routine_or_community_health_days",
        "from_stabilisation_centre",
        "stabilisation_centre_refusal",
    },
    "otp_referral_source": {"community_volunteer", "other", "self_referred"},
    "otp_bilateral_pitting_oedema": {"plus", "plus_plus", "plus_plus_plus"},
}
# Distinctive values that must never reach audit metadata.
SENSITIVE = (
    "OTP-REG-7731",
    "CHW Halima",
    "7.250",
    "71.30",
    "-3.400",
    '"community"',
    '"plus_plus"',
    '"new_admission"',
    '"new_case"',
)


def load_migration(revision):
    path = next(Path("alembic/versions").glob(f"{revision}_*.py"))
    spec = importlib.util.spec_from_file_location(f"migration_{revision}", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def relabel_admissions(world, *, legacy):
    """At a pre-D6 schema only: mark OTP admissions as captured on the removed card (or back).

    Downgrades below the Stage 14 migration need legacy-card rows; the label is taken from that
    earlier migration so no Stage 15 source names the removed version.
    """
    stage14 = load_migration(PRE_D6)
    async with world.env.database.engine.begin() as connection:
        await connection.execute(
            text("UPDATE otp_admissions SET form_version = :version"),
            {"version": stage14.LEGACY if legacy else stage14.NIGERIAN},
        )


async def allow_otp(world, *, user=None, node="af", permissions=None, code="otp_worker"):
    await allow_sfp(
        world,
        user=user,
        node=node,
        permissions=permissions or OTP_PERMISSIONS + ["patients.read"],
        code=code,
    )


def otp_body(world, patient_ref, **changes):
    body = {
        "patient_id": patient_ref,
        "service_location_id": world.nodes["af"]["id"],
        "admission_date": "2025-03-03",
        "otp_registration_number": "OTP-REG-7731",
        "age_months": 26,
        "distance_to_home_hours": "1.50",
        "referral_source_code": "community",
        "card_readmission": False,
        "card_relapse": False,
        "card_defaulter": False,
        "entry_category_code": "new_case",
        "entry_subtype_code": "new_admission",
        "bilateral_pitting_oedema_code": "plus_plus",
        "muac_mm": 114,
        "weight_kg": "7.250",
        "height_length_cm": "71.30",
        "wfh_value": "-3.400",
        "wfh_reference_standard": "who_z_score",
        "admission_criterion_oedema": True,
        "admission_criterion_muac": True,
        "admission_criterion_wfh": False,
        "community_health_worker_name": "CHW Halima",
    }
    body.update(changes)
    return body


def minimal_body(world, patient_ref, **changes):
    body = {
        "patient_id": patient_ref,
        "service_location_id": world.nodes["af"]["id"],
        "admission_date": "2025-03-03",
    }
    body.update(changes)
    return body


async def admit(world, patient_ref, *, expected=201, headers=None, **changes):
    response = await world.env.client.post(
        OTP, headers=headers or world.worker_headers, json=otp_body(world, patient_ref, **changes)
    )
    assert response.status_code == expected, response.text
    return response


def assert_minimal(details):
    serialized = json.dumps(details, sort_keys=True)
    for value in SENSITIVE:
        assert value not in serialized
    assert not {
        "otp_registration_number",
        "community_health_worker_name",
        "muac_mm",
        "weight_kg",
        "height_length_cm",
        "wfh_value",
        "entry_subtype_code",
        "before",
        "after",
    } & set(details)


async def test_create_list_detail_reuses_episode_and_leaves_sfp_untouched(world):
    w = world
    await allow_sfp(w, permissions=SFP_CREATE_READ)
    await allow_otp(w)
    child = await patient(w, name="Otp Child")
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201, sfp.text

    created = (await admit(w, child["id"])).json()
    assert created["admission_date"] == "2025-03-03"
    assert created["otp_registration_number"] == "OTP-REG-7731"
    assert created["age_months"] == 26
    assert created["distance_to_home_hours"] == "1.50"
    assert created["referral_source"] == {"code": "community", "label": "Community"}
    assert created["entry_category"] == {"code": "new_case", "label": "New case"}
    assert created["entry_subtype"] == {"code": "new_admission", "label": "New admission"}
    assert created["bilateral_pitting_oedema"] == {"code": "plus_plus", "label": "++"}
    assert created["form_version"] == NIGERIAN
    assert created["muac_mm"] == 114
    assert created["weight_kg"] == "7.250"
    assert created["height_length_cm"] == "71.30"
    assert (created["wfh_value"], created["wfh_reference_standard"]) == ("-3.400", "who_z_score")
    assert created["community_health_worker_name"] == "CHW Halima"
    assert created["previous_otp_admission_id"] is None
    assert (created["admission_criterion_oedema"], created["admission_criterion_wfh"]) == (
        True,
        False,
    )
    # Removed with D6: no legacy-card field is part of the response any more.
    assert not {"referrer_name", "admission_type", "admission_route", "wfh_as_recorded"} & set(
        created
    )
    assert created["component_enrollment"]["component_code"] == "outpatient_care"
    assert created["component_enrollment"]["status"] == "active"
    assert created["component_enrollment"]["service_location"]["id"] == w.nodes["af"]["id"]
    # Existing open Episode is reused rather than a second one opened.
    assert created["episode"]["id"] == sfp.json()["episode"]["id"]
    assert created["episode"]["status"] == "open"

    listed = await w.env.client.get(OTP, headers=w.worker_headers)
    assert listed.status_code == 200 and listed.json()["total"] == 1
    item = listed.json()["items"][0]
    assert item["id"] == created["id"] and "muac_mm" not in item
    filtered = await w.env.client.get(
        OTP,
        headers=w.worker_headers,
        params={"otp_registration_number": "OTP-REG-7731", "form_version": NIGERIAN},
    )
    assert filtered.json()["total"] == 1
    none = await w.env.client.get(
        OTP, headers=w.worker_headers, params={"admission_date_from": "2025-03-04"}
    )
    assert none.json()["total"] == 0
    detail = await w.env.client.get(f"{OTP}/{created['id']}", headers=w.worker_headers)
    assert detail.status_code == 200 and detail.json() == created

    async with w.env.database.session_factory() as db, db.begin():
        sfp_enrollment = await db.get(
            ComponentEnrollment, UUID(sfp.json()["component_enrollment"]["id"])
        )
        assert sfp_enrollment.ended_on is None
        assert await db.scalar(select(func.count()).select_from(SfpAdmission)) == 1
        assert await db.scalar(select(func.count()).select_from(CmamEpisode)) == 1
        episode = await db.get(CmamEpisode, UUID(created["episode"]["id"]))
        assert episode.closed_on is None
        record = await db.get(OtpAdmission, UUID(created["id"]))
        enrollment = await db.get(ComponentEnrollment, record.component_enrollment_id)
        component = await db.get(ProgrammeComponent, enrollment.component_id)
        assert component.code == "outpatient_care"
        assert enrollment.enrolled_by_user_id == w.worker.id
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.OTP_ADMISSION_CREATED.value,
                    AuditEvent.resource_id == record.id,
                )
            )
        )
        assert len(events) == 1 and events[0].actor_user_id == w.worker.id
        assert events[0].location_id == UUID(w.nodes["af"]["id"])
        assert events[0].category == "otp"
        # Stage 14 adds the (non-sensitive) form version to the identifiers.
        assert set(events[0].details) == {
            "otp_admission_id",
            "patient_id",
            "episode_id",
            "component_enrollment_id",
            "form_version",
        }
        assert events[0].details["form_version"] == NIGERIAN
        assert_minimal(events[0].details)


async def test_optional_fields_validation_and_protected_inputs(world):
    w = world
    await allow_otp(w)
    child = await patient(w, name="Minimal Child")
    minimal = await w.env.client.post(
        OTP, headers=w.worker_headers, json=minimal_body(w, child["id"])
    )
    assert minimal.status_code == 201, minimal.text
    body = minimal.json()
    assert body["form_version"] == NIGERIAN
    assert body["entry_category"] is None and body["wfh_value"] is None
    assert body["admission_criterion_muac"] is False

    other = await patient(w, name="Invalid Child", dob="2021-05-05")
    cases = [
        ({"admission_date": "2999-01-01"}, 400, "OTP_ADMISSION_DATE_INVALID"),
        ({"entry_category_code": "relapse"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"entry_subtype_code": "plus"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"referral_source_code": "plus"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"bilateral_pitting_oedema_code": "+"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        # Removed with D6: the legacy value lists are no longer valid codes.
        ({"referral_source_code": "community_volunteer"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"form_version": "ng_other_card"}, 400, "OTP_FORM_VERSION_INVALID"),
        ({"muac_mm": -1}, 422, None),
        ({"muac_mm": "114"}, 422, None),
        ({"muac_mm": 11.4}, 422, None),
        ({"weight_kg": "NaN"}, 422, None),
        ({"height_length_cm": "Infinity"}, 422, None),
        ({"wfh_value": "-3.4001"}, 422, None),
        ({"distance_to_home_hours": "-1"}, 422, None),
        ({"age_months": -1}, 422, None),
        ({"age_months": 2.5}, 422, None),
        ({"community_health_worker_name": "   "}, 422, None),
        ({"community_health_worker_name": "x" * 201}, 422, None),
        ({"form_version": "x" * 65}, 422, None),
        # Removed with D6: legacy-card fields are unknown request fields.
        ({"referrer_name": "Volunteer"}, 422, None),
        ({"admission_type_code": "new_case"}, 422, None),
        ({"admission_route_code": "from_stabilisation_centre"}, 422, None),
        ({"readmission_relapse": True}, 422, None),
        ({"additional_information": "Lives far"}, 422, None),
        ({"admission_criterion_other": "Clinician noted"}, 422, None),
        ({"wfh_as_recorded": "-3.4 Z"}, 422, None),
        ({"component_enrollment_id": str(uuid4())}, 422, None),
        ({"episode_id": str(uuid4())}, 422, None),
        ({"actor_user_id": str(uuid4())}, 422, None),
        ({"sfp_registration_number": "SFP-1"}, 422, None),
        ({"patient_id": str(uuid4())}, 404, None),
    ]
    for changes, expected, code in cases:
        response = await admit(w, other["id"], expected=expected, **changes)
        if code:
            assert response.json()["error"]["code"] == code, changes
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 1
        assert (
            await db.scalar(
                select(func.count())
                .select_from(CmamEpisode)
                .where(CmamEpisode.patient_id == UUID(other["id"]))
            )
            == 0
        )


async def test_duplicate_active_outpatient_enrollment_and_concurrency(world):
    w = world
    await allow_otp(w)
    first = await patient(w, name="Duplicate Child")
    await admit(w, first["id"])
    duplicate = await admit(w, first["id"], expected=409)
    assert duplicate.json()["error"]["code"] == "CMAM_ACTIVE_ENROLLMENT_EXISTS"

    second = await patient(w, name="Concurrent Child", dob="2021-07-07")

    async def submit():
        return await w.env.client.post(
            OTP, headers=w.worker_headers, json=otp_body(w, second["id"])
        )

    results = await asyncio.gather(submit(), submit())
    assert sorted(response.status_code for response in results) == [201, 409]
    async with w.env.database.session_factory() as db, db.begin():
        count = await db.scalar(
            select(func.count())
            .select_from(OtpAdmission)
            .join(
                ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id
            )
            .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
            .where(CmamEpisode.patient_id == UUID(second["id"]))
        )
        assert count == 1
        events = await db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_code == EventCode.OTP_ADMISSION_CREATED.value)
        )
        assert events == 2


async def test_permissions_location_scope_and_patient_visibility(world):
    w = world
    child = await patient(w, name="Scoped Otp")
    unauthenticated = await w.env.client.post(OTP, json=otp_body(w, child["id"]))
    assert unauthenticated.status_code == 401
    no_role = await admit(w, child["id"], expected=403)
    assert no_role.status_code == 403

    await allow_otp(w)
    created = (await admit(w, child["id"])).json()

    await allow_otp(
        w,
        user=w.other.id,
        node="bf",
        permissions=["patients.read", "otp.admissions.read", "otp.admissions.create"],
        code="otp_remote",
    )
    remote = await login(w.env, w.other.email)
    hidden = await w.env.client.get(f"{OTP}/{created['id']}", headers=remote)
    assert hidden.status_code == 404
    guessed = await w.env.client.get(f"{OTP}/{uuid4()}", headers=remote)
    assert guessed.status_code == 404
    assert hidden.json()["error"]["code"] == guessed.json()["error"]["code"]
    page = await w.env.client.get(OTP, headers=remote, params={"patient_id": child["id"]})
    assert page.status_code == 200 and page.json()["total"] == 0
    # Creating at the actor's own site for a Patient they cannot see is indistinguishable
    # from a missing Patient; creating at a site outside their scope is forbidden.
    invisible = await admit(
        w, child["id"], expected=404, headers=remote, service_location_id=w.nodes["bf"]["id"]
    )
    assert invisible.json()["error"]["code"] == "PATIENT_NOT_FOUND"
    await admit(w, child["id"], expected=403, headers=remote)
    stale_patch = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=remote,
        json={"expected_updated_at": created["updated_at"], "age_months": 27},
    )
    assert stale_patch.status_code == 404

    await allow_otp(
        w,
        user=w.other.id,
        node="af",
        permissions=["patients.read", "otp.admissions.read"],
        code="otp_reader",
    )
    reader = await login(w.env, w.other.email)
    readable = await w.env.client.get(f"{OTP}/{created['id']}", headers=reader)
    assert readable.status_code == 200
    forbidden = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=reader,
        json={"expected_updated_at": created["updated_at"], "age_months": 27},
    )
    assert forbidden.status_code == 403


async def test_correction_is_optimistic_protected_and_minimally_audited(world):
    w = world
    await allow_otp(w)
    child = await patient(w, name="Correct Otp")
    created = (await admit(w, child["id"])).json()
    corrected = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": created["updated_at"],
            "entry_category_code": "old_case",
            "entry_subtype_code": "transfer_from_other_otp",
            "referral_source_code": None,
            "muac_mm": 116,
            "card_readmission": True,
            "community_health_worker_name": None,
        },
    )
    assert corrected.status_code == 200, corrected.text
    result = corrected.json()
    assert result["entry_category"]["code"] == "old_case"
    assert result["entry_subtype"]["code"] == "transfer_from_other_otp"
    assert result["referral_source"] is None
    assert result["muac_mm"] == 116
    assert result["card_readmission"] is True
    assert result["community_health_worker_name"] is None
    assert result["component_enrollment"]["id"] == created["component_enrollment"]["id"]
    assert result["patient"]["id"] == created["patient"]["id"]
    assert result["updated_at"] != created["updated_at"]

    stale = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "age_months": 30},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "OTP_ADMISSION_VERSION_CONFLICT"

    for protected in [
        {"patient_id": str(uuid4())},
        {"component_enrollment_id": str(uuid4())},
        {"episode_id": str(uuid4())},
        {"service_location_id": w.nodes["bf"]["id"]},
        {"admission_date": "2025-03-01"},
        {"enrolled_on": "2025-03-01"},
        {"ended_on": "2025-03-09"},
        {"actor_user_id": str(uuid4())},
        {"form_version": NIGERIAN},
        # Removed with D6: legacy-card fields cannot be corrected either.
        {"referrer_name": "Volunteer"},
        {"admission_type_code": "relapse"},
        {"wfh_as_recorded": "-3"},
    ]:
        rejected = await w.env.client.patch(
            f"{OTP}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": result["updated_at"], **protected},
        )
        assert rejected.status_code == 422, protected
    for invalid in [{}, {"admission_criterion_muac": None}]:
        rejected = await w.env.client.patch(
            f"{OTP}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": result["updated_at"], **invalid},
        )
        assert rejected.status_code == 422
    no_timezone = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": "2025-03-03T10:00:00", "age_months": 30},
    )
    assert no_timezone.status_code == 422

    async with w.env.database.session_factory() as db, db.begin():
        record = await db.get(OtpAdmission, UUID(created["id"]))
        enrollment = await db.get(ComponentEnrollment, record.component_enrollment_id)
        assert enrollment.ended_on is None
        assert str(enrollment.enrolled_on) == "2025-03-03"
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.OTP_ADMISSION_CORRECTED.value,
                    AuditEvent.resource_id == record.id,
                )
            )
        )
        assert len(events) == 1
        assert events[0].details["changed_fields"] == [
            "card_readmission",
            "community_health_worker_name",
            "entry_category_code",
            "entry_subtype_code",
            "muac_mm",
            "referral_source_code",
        ]
        assert_minimal(events[0].details)
        for value in ('"old_case"', '"transfer_from_other_otp"', "116"):
            assert value not in json.dumps(events[0].details)


@pytest.mark.parametrize("failure", ["audit", "persistence"])
async def test_admission_failure_rolls_back_episode_enrollment_and_admission(
    world, monkeypatch, request, failure
):
    w = world
    await allow_otp(w)
    child = await patient(w, name=f"Rollback {failure}")
    if failure == "audit":
        original = AuditService.record_event

        async def fail_event(self, event_code, **kwargs):
            if event_code == EventCode.OTP_ADMISSION_CREATED:
                raise RuntimeError("synthetic OTP audit failure")
            return await original(self, event_code, **kwargs)

        monkeypatch.setattr(AuditService, "record_event", fail_event)
    else:

        def fail_flush(session, _flush_context, _instances):
            if any(isinstance(instance, OtpAdmission) for instance in session.new):
                raise RuntimeError("synthetic OTP admission persistence failure")

        event.listen(Session, "before_flush", fail_flush)
        request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_flush))

    response = await w.env.client.post(OTP, headers=w.worker_headers, json=otp_body(w, child["id"]))
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(CmamEpisode)
                .where(CmamEpisode.patient_id == UUID(child["id"]))
            )
            == 0
        )
        assert await db.scalar(select(func.count()).select_from(ComponentEnrollment)) == 0
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("CMAM.%"))
            )
            == 0
        )


async def test_correction_audit_failure_rolls_back(world, monkeypatch):
    w = world
    await allow_otp(w)
    child = await patient(w, name="Correction Rollback")
    created = (await admit(w, child["id"])).json()
    original = AuditService.record_event

    async def fail_event(self, event_code, **kwargs):
        if event_code == EventCode.OTP_ADMISSION_CORRECTED:
            raise RuntimeError("synthetic OTP correction audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    response = await w.env.client.patch(
        f"{OTP}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "age_months": 31},
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        record = await db.get(OtpAdmission, UUID(created["id"]))
        assert record.age_months == 26
        assert record.updated_at.isoformat().startswith(created["updated_at"][:19])


async def test_sfp_exit_does_not_create_otp_and_closed_episode_blocks_admission(world):
    w = world
    await allow_sfp(
        w, permissions=SFP_CREATE_READ + ["sfp.exits.create", "sfp.exits.read"], code="sfp_exit"
    )
    await allow_otp(w)
    child = await patient(w, name="Sfp Exit Child")
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201, sfp.text
    exited = await w.env.client.post(
        f"{SFP}/{sfp.json()['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "referral", "exit_date": "2025-02-14"},
    )
    assert exited.status_code == 201, exited.text
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpExitRecord)) == 1
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 0
        episode = await db.get(CmamEpisode, UUID(sfp.json()["episode"]["id"]))
        assert episode.closed_on is None

    # A separate, explicit OTP admission reuses the still-open Episode.
    created = (await admit(w, child["id"])).json()
    assert created["episode"]["id"] == sfp.json()["episode"]["id"]

    # An admission dated before the open Episode started is rejected by the Stage 7 rules.
    early = await patient(w, name="Early Child", dob="2021-09-09")
    await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, early["id"], admission_date="2025-03-01"),
    )
    rejected = await admit(w, early["id"], expected=400, admission_date="2025-02-20")
    assert rejected.json()["error"]["code"] == "CMAM_ENROLLMENT_DATE_INVALID"


async def check_schema_matches_models(world):
    async with world.env.database.engine.begin() as connection:

        def check_schema(sync_connection):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync_connection
            command.check(config)

        await connection.run_sync(check_schema)


async def test_stage12_migration_seeds_roundtrip_and_refuses_destructive_downgrade(world):
    w = world
    async with w.env.database.session_factory() as db, db.begin():
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.like("otp.admissions.%"))
            )
        )
        assert grants == {("system_administrator", code) for code in OTP_PERMISSIONS}
        # Removed with D6: the Stage 12 value lists no longer exist at head.
        assert not await db.scalar(
            select(func.count())
            .select_from(ReferenceSet)
            .where(ReferenceSet.code.in_(list(STAGE12_REFERENCE_SETS)))
        )

    migration = load_migration("d4229f3cb64a")
    assert (migration.revision, migration.down_revision) == ("d4229f3cb64a", "6b18c3d9a542")

    # Prior-stage history survives a disposable downgrade and re-upgrade.
    await allow_sfp(w, permissions=SFP_CREATE_READ)
    child = await patient(w, name="Migration Child")
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201

    # Below the Stage 15 Part A migration the Stage 12 sets are restored exactly, and the
    # Stage 12 seeding stays idempotent there.
    await w.env.migrate(PRE_D6, downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        for set_code, codes in STAGE12_REFERENCE_SETS.items():
            reference_set = await db.scalar(
                select(ReferenceSet).where(ReferenceSet.code == set_code)
            )
            assert reference_set.id == migration.SET_IDS[set_code]
            assert reference_set.is_system and reference_set.is_active
            values = {
                row.code: row.id
                for row in await db.execute(
                    select(ReferenceValue.code, ReferenceValue.id).where(
                        ReferenceValue.reference_set_id == reference_set.id
                    )
                )
            }
            assert set(values) == codes
            assert all(migration.VALUE_IDS[(set_code, c)] == i for c, i in values.items())
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Permission)
                .where(Permission.code.like("otp.admissions.%"))
            )
            == 3
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceValue)
                .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                .where(ReferenceSet.code.in_(list(STAGE12_REFERENCE_SETS)))
            )
            == 12
        )

    await w.env.migrate("6b18c3d9a542", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('otp_admissions')"))
        assert await db.get(SfpAdmission, UUID(sfp.json()["id"])) is not None
        assert not await db.scalar(
            select(func.count()).select_from(Permission).where(Permission.code.like("otp.%"))
        )
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
        assert await db.get(SfpAdmission, UUID(sfp.json()["id"])) is not None

    # With real OTP history the downgrade refuses rather than dropping it. A Nigerian-card
    # admission is first refused by the Stage 14 migration (nothing is changed) ...
    await allow_otp(w)
    created = await w.env.client.post(
        OTP,
        headers=w.worker_headers,
        json=minimal_body(w, child["id"], admission_date=sfp.json()["admission_date"]),
    )
    assert created.status_code == 201, created.text
    with pytest.raises(RuntimeError, match="Stage 14 downgrade refused"):
        await w.env.migrate("6b18c3d9a542", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 1
    # ... and a pre-Stage 14 (legacy-labelled) admission by the Stage 12 migration itself.
    await w.env.migrate(PRE_D6, downgrade=True)
    await relabel_admissions(w, legacy=True)
    with pytest.raises(RuntimeError, match="Stage 12 downgrade refused"):
        await w.env.migrate("6b18c3d9a542", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == PRE_D6
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
    await relabel_admissions(w, legacy=False)
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
        assert await db.scalar(select(func.count()).select_from(OtpAdmission)) == 1
    await check_schema_matches_models(w)


async def test_admission_date_is_enrollment_date(world):
    w = world
    await allow_otp(w)
    child = await patient(w, name="Date Child")
    created = (await admit(w, child["id"], admission_date="2025-01-15")).json()
    async with w.env.database.session_factory() as db, db.begin():
        record = await db.get(OtpAdmission, UUID(created["id"]))
        enrollment = await db.get(ComponentEnrollment, record.component_enrollment_id)
        assert enrollment.enrolled_on == date(2025, 1, 15)
        episode = await db.get(CmamEpisode, enrollment.episode_id)
        assert episode.opened_on == date(2025, 1, 15)
