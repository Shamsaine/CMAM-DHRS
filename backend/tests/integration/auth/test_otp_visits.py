"""Stage 13 OTP follow-up visits, rewritten to the Nigerian card in Stage 15 (D6)."""

import json
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, text, update
from sqlalchemy.orm import Session
from test_locations import login
from test_otp_admissions import (
    HEAD,
    OTP,
    OTP_PERMISSIONS,
    PRE_D6,
    admit,
    allow_otp,
    check_schema_matches_models,
    load_migration,
    minimal_body,
    relabel_admissions,
)
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpFollowUpVisit
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
VISITS = "/api/v1/otp/visits"
VISIT_PERMISSIONS = ["otp.visits.read", "otp.visits.create", "otp.visits.correct"]
ALL = OTP_PERMISSIONS + VISIT_PERMISSIONS + ["patients.read"]
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
# Nigerian card legend (Annex 6), the only visit outcome list since D6.
OUTCOMES = {
    "absent": "A = Absent",
    "defaulter": "D = Defaulter",
    "transferred_to_inpatient": "T = Transfer to inpatient",
    "refused_inpatient_care": "R = Refused inpatient care",
    "died": "X = Died",
    "recovered": "R = Recovered",
    "non_recovered": "NR = Non-recovered",
}
# Stage 13 (removed with D6) lists, only present below the Stage 15 Part A migration.
STAGE13_OUTCOMES = {
    "ok_continue": "OK = Continue",
    "absent": "A = Absent",
    "defaulter": "DF = Defaulter",
    "transfer": "T = Transfer",
    "refused_referral": "RR = Refused referral",
    "cured": "C = Cured",
    "non_responder": "NR = Non-responder",
    "home_visit": "HV = Home visit",
    "died": "D = Died",
}
STAGE13_RUTF = {"passed": "Passed", "failed": "Failed"}
# Distinctive values that must never reach audit metadata.
SENSITIVE = (
    "2025-03-17",
    "7.480",
    "71.90",
    "-2.900",
    "37.8",
    "Amoxicillin course",
    "Examiner Bello",
    '"absent"',
    '"good"',
    '"plus"',
)


def visits_url(admission_id):
    return f"{OTP}/{admission_id}/visits"


def visit_body(**changes):
    body = {
        "visit_date": "2025-03-17",
        "visit_number": 2,
        "bilateral_pitting_oedema_code": "plus",
        "muac_mm": 117,
        "weight_kg": "7.480",
        "weight_loss": False,
        "no_weight_change": False,
        "height_length_cm": "71.90",
        "wfh_value": "-2.900",
        "wfh_reference_standard": "who_z_score",
        "diarrhoea_days": 1,
        "vomiting_days": 0,
        "fever_days": 2,
        "cough_days": 0,
        "temperature_c": "37.8",
        "respiratory_rate_per_min": 38,
        "dehydrated": False,
        "palmar_pallor_anaemia": True,
        "superficial_infection": False,
        "rutf_test_code": "good",
        "action_medication_required": True,
        "action_medication_details": "Amoxicillin course\nday 2",
        "rutf_sachets_dispensed": 14,
        "examiner_name": "Examiner Bello",
        "visit_outcome_code": "absent",
    }
    body.update(changes)
    return body


async def record(world, admission_id, *, expected=201, headers=None, body=None, **changes):
    response = await world.env.client.post(
        visits_url(admission_id),
        headers=headers or world.worker_headers,
        json=body if body is not None else visit_body(**changes),
    )
    assert response.status_code == expected, response.text
    return response


async def admitted(world, name, *, dob="2020-02-29", permissions=None, code="otp_visit_worker"):
    await allow_otp(world, permissions=permissions or ALL, code=code)
    child = await patient(world, name=name, dob=dob)
    return child, (await admit(world, child["id"])).json()


def assert_minimal(details):
    serialized = json.dumps(details, sort_keys=True)
    for value in SENSITIVE:
        assert value not in serialized
    assert not {
        "visit_date",
        "visit_number",
        "muac_mm",
        "weight_kg",
        "temperature_c",
        "examiner_name",
        "action_medication_details",
        "palmar_pallor_anaemia",
        "visit_outcome_code",
        "before",
        "after",
    } & set(details)


async def test_create_list_detail_and_minimal_audit(world):
    w = world
    child, admission = await admitted(w, "Visit Child")
    created = (await record(w, admission["id"])).json()
    assert created["otp_admission_id"] == admission["id"]
    assert created["visit_date"] == "2025-03-17" and created["visit_number"] == 2
    assert created["bilateral_pitting_oedema"] == {"code": "plus", "label": "+"}
    assert created["form_version"] == NIGERIAN
    assert (created["muac_mm"], created["weight_kg"], created["height_length_cm"]) == (
        117,
        "7.480",
        "71.90",
    )
    assert (created["wfh_value"], created["wfh_reference_standard"]) == ("-2.900", "who_z_score")
    assert created["temperature_c"] == "37.8"
    assert (created["diarrhoea_days"], created["fever_days"]) == (1, 2)
    assert created["respiratory_rate_per_min"] == 38
    assert created["palmar_pallor_anaemia"] is True
    assert created["rutf_test"] == {"code": "good", "label": "Good"}
    assert created["action_medication_required"] is True and created["dehydrated"] is False
    assert created["action_medication_details"] == "Amoxicillin course\nday 2"
    assert created["rutf_sachets_dispensed"] == 14
    assert created["examiner_name"] == "Examiner Bello"
    assert created["visit_outcome"] == {"code": "absent", "label": "A = Absent"}
    assert created["admission"]["id"] == admission["id"]
    assert created["admission"]["patient"]["id"] == child["id"]
    # Removed with D6: no legacy-card visit field is part of the response.
    assert not {
        "week_number",
        "wfh_as_recorded",
        "anaemia_palmar_pallor_as_recorded",
        "skin_infection",
        "action_needed",
        "other_medication",
    } & set(created)

    minimal = (await record(w, admission["id"], body={"visit_date": "2025-03-10"})).json()
    assert minimal["visit_number"] is None and minimal["visit_outcome"] is None
    assert minimal["muac_mm"] is None and minimal["palmar_pallor_anaemia"] is None

    listed = await w.env.client.get(visits_url(admission["id"]), headers=w.worker_headers)
    assert listed.status_code == 200, listed.text
    page = listed.json()
    assert page["total"] == 2 and page["admission"]["id"] == admission["id"]
    # Ordered by visit date, not by visit number or insertion.
    assert [item["id"] for item in page["items"]] == [minimal["id"], created["id"]]
    ranged = await w.env.client.get(
        visits_url(admission["id"]),
        headers=w.worker_headers,
        params={"visit_date_from": "2025-03-11", "visit_date_to": "2025-03-31"},
    )
    assert [item["id"] for item in ranged.json()["items"]] == [created["id"]]
    backwards = await w.env.client.get(
        visits_url(admission["id"]),
        headers=w.worker_headers,
        params={"visit_date_from": "2025-03-31", "visit_date_to": "2025-03-11"},
    )
    assert backwards.status_code == 422
    detail = await w.env.client.get(f"{VISITS}/{created['id']}", headers=w.worker_headers)
    assert detail.status_code == 200 and detail.json() == created

    async with w.env.database.session_factory() as db, db.begin():
        events = list(
            await db.scalars(
                select(AuditEvent)
                .where(AuditEvent.event_code == EventCode.OTP_VISIT_CREATED.value)
                .order_by(AuditEvent.occurred_at)
            )
        )
        assert len(events) == 2
        first = next(e for e in events if e.resource_id == UUID(created["id"]))
        assert first.category == "otp" and first.actor_user_id == w.worker.id
        assert first.resource_type == "otp_follow_up_visit"
        assert first.location_id == UUID(w.nodes["af"]["id"])
        assert first.details == {
            "otp_follow_up_visit_id": created["id"],
            "otp_admission_id": admission["id"],
            "patient_id": child["id"],
            "component_enrollment_id": admission["component_enrollment"]["id"],
        }
        assert_minimal(first.details)


async def test_visit_number_is_optional_unbounded_and_not_unique(world):
    w = world
    _, admission = await admitted(w, "Week Child")
    numbers = [1, 1, 12, 13, 40, None]
    for offset, number in enumerate(numbers):
        day = (date(2025, 3, 3) + timedelta(days=offset)).isoformat()
        created = (await record(w, admission["id"], visit_date=day, visit_number=number)).json()
        assert created["visit_number"] == number
    # Two columns on the same day are both kept: no cadence or uniqueness rule.
    await record(w, admission["id"], visit_date="2025-03-03", visit_number=2)
    page = await w.env.client.get(
        visits_url(admission["id"]), headers=w.worker_headers, params={"page_size": 50}
    )
    assert page.json()["total"] == 7
    # The admission date itself and today are both acceptable visit dates.
    await record(w, admission["id"], visit_date=date.today().isoformat())


async def test_validation_and_protected_inputs(world):
    w = world
    _, admission = await admitted(w, "Invalid Visit")
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    cases = [
        ({"visit_date": tomorrow}, 400, "OTP_VISIT_DATE_INVALID"),
        ({"visit_date": "2025-03-02"}, 400, "OTP_VISIT_DATE_INVALID"),
        ({"visit_outcome_code": "relapse"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"rutf_test_code": "absent"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"bilateral_pitting_oedema_code": "recovered"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        # Removed with D6: the Stage 13 value lists are no longer valid codes.
        ({"visit_outcome_code": "cured"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"visit_outcome_code": "ok_continue"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"rutf_test_code": "passed"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"visit_date": None}, 422, None),
        ({"visit_number": 0}, 422, None),
        ({"visit_number": -1}, 422, None),
        ({"visit_number": 1.5}, 422, None),
        ({"visit_number": "2"}, 422, None),
        ({"muac_mm": -1}, 422, None),
        ({"muac_mm": "117"}, 422, None),
        ({"weight_kg": "NaN"}, 422, None),
        ({"temperature_c": "Infinity"}, 422, None),
        ({"temperature_c": "37.25"}, 422, None),
        ({"temperature_c": "-1"}, 422, None),
        ({"diarrhoea_days": -1}, 422, None),
        ({"respiratory_rate_per_min": -1}, 422, None),
        ({"rutf_sachets_dispensed": -1}, 422, None),
        ({"palmar_pallor_anaemia": "maybe"}, 422, None),
        ({"action_medication_details": "   "}, 422, None),
        ({"action_medication_details": "x" * 501}, 422, None),
        ({"examiner_name": "Bad\x00Name"}, 422, None),
        ({"wfh_reference_standard": None}, 422, None),
        ({"wfh_value": "-2.9001"}, 422, None),
        ({"dehydrated": "maybe"}, 422, None),
        # Removed with D6: legacy-card visit fields are unknown request fields.
        ({"week_number": 2}, 422, None),
        ({"wfh_as_recorded": "-2.9 Z"}, 422, None),
        ({"anaemia_palmar_pallor_as_recorded": "Faint pallor"}, 422, None),
        ({"skin_infection": False}, 422, None),
        ({"action_needed": True}, 422, None),
        ({"other_medication": "Amoxicillin"}, 422, None),
        ({"otp_admission_id": str(uuid4())}, 422, None),
        ({"patient_id": str(uuid4())}, 422, None),
        ({"component_enrollment_id": str(uuid4())}, 422, None),
        ({"episode_id": str(uuid4())}, 422, None),
        ({"actor_user_id": str(uuid4())}, 422, None),
        ({"ended_on": "2025-03-20"}, 422, None),
        ({"status": "closed"}, 422, None),
    ]
    for changes, expected, code in cases:
        response = await record(w, admission["id"], expected=expected, **changes)
        if code:
            assert response.json()["error"]["code"] == code, changes
    missing_date = visit_body()
    del missing_date["visit_date"]
    await record(w, admission["id"], expected=422, body=missing_date)
    unknown = await record(w, uuid4(), expected=404)
    assert unknown.json()["error"]["code"] == "OTP_ADMISSION_NOT_FOUND"
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("OTP.VISIT_%"))
            )
            == 0
        )


async def test_outcomes_have_no_lifecycle_effect(world):
    w = world
    await allow_sfp(w, permissions=SFP_CREATE_READ, code="sfp_for_visits")
    await allow_otp(w, permissions=ALL, code="otp_visit_worker")
    child = await patient(w, name="Outcome Child")
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201, sfp.text
    admission = (await admit(w, child["id"])).json()
    async with w.env.database.session_factory() as db, db.begin():
        before_admission = (await db.get(OtpAdmission, UUID(admission["id"]))).updated_at
        before_patient = (await db.get(Patient, UUID(child["id"]))).updated_at

    # Every legend value, including the "terminal-looking" ones, is only an observation: an
    # exit is recorded only through the Stage 15 exit endpoint.
    order = ["recovered", "died", "defaulter", "transferred_to_inpatient", "non_recovered"]
    order += [code for code in OUTCOMES if code not in order]
    for offset, code in enumerate(order):
        day = (date(2025, 3, 10) + timedelta(days=offset)).isoformat()
        created = (await record(w, admission["id"], visit_date=day, visit_outcome_code=code)).json()
        assert created["visit_outcome"] == {"code": code, "label": OUTCOMES[code]}
        assert created["admission"]["component_enrollment"]["status"] == "active"
        assert created["admission"]["episode"]["status"] == "open"
    corrected = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "visit_outcome_code": "died"},
    )
    assert corrected.status_code == 200, corrected.text

    async with w.env.database.session_factory() as db, db.begin():
        enrollments = list(await db.scalars(select(ComponentEnrollment)))
        assert len(enrollments) == 2 and all(e.ended_on is None for e in enrollments)
        assert all(e.ended_by_user_id is None for e in enrollments)
        episodes = list(await db.scalars(select(CmamEpisode)))
        assert len(episodes) == 1 and episodes[0].closed_on is None
        assert (await db.get(OtpAdmission, UUID(admission["id"]))).updated_at == before_admission
        assert (await db.get(Patient, UUID(child["id"]))).updated_at == before_patient
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == len(OUTCOMES)
        lifecycle = await db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.event_code.in_(
                    [
                        EventCode.CMAM_EPISODE_CLOSED.value,
                        EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED.value,
                        EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED.value,
                    ]
                )
            )
        )
        assert lifecycle == 0


async def test_ended_enrollment_blocks_new_visits_but_allows_corrections(world):
    w = world
    _, admission = await admitted(w, "Ended Child")
    created = (await record(w, admission["id"])).json()
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ComponentEnrollment)
            .where(ComponentEnrollment.id == UUID(admission["component_enrollment"]["id"]))
            .values(ended_on=date(2025, 4, 1), ended_by_user_id=w.worker.id)
        )
    blocked = await record(w, admission["id"], expected=409, visit_date="2025-03-20")
    assert blocked.json()["error"]["code"] == "OTP_VISIT_ENROLLMENT_ENDED"
    corrected = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "examiner_name": "Examiner Musa"},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["examiner_name"] == "Examiner Musa"
    assert corrected.json()["admission"]["component_enrollment"]["status"] == "ended"
    history = await w.env.client.get(visits_url(admission["id"]), headers=w.worker_headers)
    assert history.status_code == 200 and history.json()["total"] == 1


async def test_permissions_location_scope_and_patient_visibility(world):
    w = world
    _, admission = await admitted(
        w, "Scoped Visit", permissions=OTP_PERMISSIONS + ["patients.read"], code="otp_only"
    )
    url = visits_url(admission["id"])
    assert (await w.env.client.post(url, json=visit_body())).status_code == 401
    assert (await w.env.client.get(url)).status_code == 401
    assert (await w.env.client.get(f"{VISITS}/{uuid4()}")).status_code == 401
    # Admission permissions alone grant nothing over visits.
    await record(w, admission["id"], expected=403)
    assert (await w.env.client.get(url, headers=w.worker_headers)).status_code == 403

    await allow_otp(w, permissions=VISIT_PERMISSIONS + ["patients.read"], code="visit_af")
    created = (await record(w, admission["id"])).json()

    await allow_otp(w, user=w.other.id, node="bf", permissions=ALL, code="visit_remote")
    remote = await login(w.env, w.other.email)
    hidden = await w.env.client.get(f"{VISITS}/{created['id']}", headers=remote)
    guessed = await w.env.client.get(f"{VISITS}/{uuid4()}", headers=remote)
    assert hidden.status_code == guessed.status_code == 404
    assert (
        hidden.json()["error"]["code"] == guessed.json()["error"]["code"] == "OTP_VISIT_NOT_FOUND"
    )
    assert (await w.env.client.get(url, headers=remote)).status_code == 404
    await record(w, admission["id"], expected=404, headers=remote)
    patched = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=remote,
        json={"expected_updated_at": created["updated_at"], "visit_number": 3},
    )
    assert patched.status_code == 404

    await allow_otp(
        w,
        user=w.other.id,
        node="af",
        permissions=["patients.read", "otp.visits.read"],
        code="visit_reader",
    )
    reader = await login(w.env, w.other.email)
    assert (await w.env.client.get(f"{VISITS}/{created['id']}", headers=reader)).status_code == 200
    assert (await w.env.client.get(url, headers=reader)).json()["total"] == 1
    forbidden = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=reader,
        json={"expected_updated_at": created["updated_at"], "visit_number": 3},
    )
    assert forbidden.status_code == 403
    # Their create grant is only at bf, so the af admission is outside their create scope.
    await record(w, admission["id"], expected=404, headers=reader)


async def test_correction_is_optimistic_protected_and_minimally_audited(world):
    w = world
    _, admission = await admitted(w, "Correct Visit")
    created = (await record(w, admission["id"])).json()
    corrected = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": created["updated_at"],
            "visit_outcome_code": "transferred_to_inpatient",
            "rutf_test_code": None,
            "muac_mm": 119,
            "temperature_c": "37.8",  # unchanged: not reported as changed
            "visit_number": 3,
            "action_medication_details": None,
            "visit_date": "2025-03-18",
        },
    )
    assert corrected.status_code == 200, corrected.text
    result = corrected.json()
    assert result["visit_outcome"]["code"] == "transferred_to_inpatient"
    assert result["rutf_test"] is None
    assert result["muac_mm"] == 119 and result["visit_number"] == 3
    assert result["action_medication_details"] is None and result["visit_date"] == "2025-03-18"
    assert result["otp_admission_id"] == created["otp_admission_id"]
    assert result["updated_at"] != created["updated_at"]

    stale = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "visit_number": 4},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "OTP_VISIT_VERSION_CONFLICT"

    version = result["updated_at"]
    for protected in [
        {"otp_admission_id": str(uuid4())},
        {"patient_id": str(uuid4())},
        {"component_enrollment_id": str(uuid4())},
        {"episode_id": str(uuid4())},
        {"service_location_id": w.nodes["bf"]["id"]},
        {"actor_user_id": str(uuid4())},
        {"created_at": "2025-03-01T00:00:00Z"},
        {"ended_on": "2025-03-20"},
        {"form_version": NIGERIAN},
        {"week_number": 3},
        {"other_medication": "x"},
    ]:
        rejected = await w.env.client.patch(
            f"{VISITS}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": version, **protected},
        )
        assert rejected.status_code == 422, protected
    for invalid in [{}, {"visit_date": None}, {"visit_number": -2}, {"wfh_value": "-2.000"}]:
        rejected = await w.env.client.patch(
            f"{VISITS}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": version, **invalid},
        )
        assert rejected.status_code == 422, invalid
    for bad_date in ["2025-03-01", (date.today() + timedelta(days=2)).isoformat()]:
        rejected = await w.env.client.patch(
            f"{VISITS}/{created['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": version, "visit_date": bad_date},
        )
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "OTP_VISIT_DATE_INVALID"
    no_timezone = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": "2025-03-17T10:00:00", "visit_number": 4},
    )
    assert no_timezone.status_code == 422
    unchanged = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": version, "visit_number": 3},
    )
    assert unchanged.status_code == 200 and unchanged.json()["updated_at"] == version

    async with w.env.database.session_factory() as db, db.begin():
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.OTP_VISIT_CORRECTED.value,
                    AuditEvent.resource_id == UUID(created["id"]),
                )
            )
        )
        assert len(events) == 1 and events[0].category == "otp"
        assert events[0].details["changed_fields"] == [
            "action_medication_details",
            "muac_mm",
            "rutf_test_code",
            "visit_date",
            "visit_number",
            "visit_outcome_code",
        ]
        assert_minimal(events[0].details)
        for value in ('"transferred_to_inpatient"', "119", "2025-03-18"):
            assert value not in json.dumps(events[0].details)


@pytest.mark.parametrize("failure", ["audit", "persistence"])
async def test_visit_failure_rolls_back(world, monkeypatch, request, failure):
    w = world
    _, admission = await admitted(w, f"Rollback {failure}")
    if failure == "audit":
        original = AuditService.record_event

        async def fail_event(self, event_code, **kwargs):
            if event_code == EventCode.OTP_VISIT_CREATED:
                raise RuntimeError("synthetic OTP visit audit failure")
            return await original(self, event_code, **kwargs)

        monkeypatch.setattr(AuditService, "record_event", fail_event)
    else:

        def fail_flush(session, _flush_context, _instances):
            if any(isinstance(instance, OtpFollowUpVisit) for instance in session.new):
                raise RuntimeError("synthetic OTP visit persistence failure")

        event.listen(Session, "before_flush", fail_flush)
        request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_flush))

    response = await w.env.client.post(
        visits_url(admission["id"]), headers=w.worker_headers, json=visit_body()
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code == EventCode.OTP_VISIT_CREATED.value)
            )
            == 0
        )


async def test_correction_audit_failure_rolls_back(world, monkeypatch):
    w = world
    _, admission = await admitted(w, "Correction Rollback")
    created = (await record(w, admission["id"])).json()
    original = AuditService.record_event

    async def fail_event(self, event_code, **kwargs):
        if event_code == EventCode.OTP_VISIT_CORRECTED:
            raise RuntimeError("synthetic OTP visit correction audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    response = await w.env.client.patch(
        f"{VISITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "visit_number": 9},
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        visit = await db.get(OtpFollowUpVisit, UUID(created["id"]))
        assert visit.visit_number == 2
        assert visit.updated_at.isoformat().startswith(created["updated_at"][:19])


async def test_stage13_migration_seeds_roundtrip_and_refuses_destructive_downgrade(world):
    w = world
    async with w.env.database.session_factory() as db, db.begin():
        grants = set(
            await db.execute(
                select(Role.code, Permission.code)
                .join(RolePermission, RolePermission.role_id == Role.id)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(Permission.code.like("otp.visits.%"))
            )
        )
        assert grants == {("system_administrator", code) for code in VISIT_PERMISSIONS}
        # Removed with D6: the Stage 13 value lists no longer exist at head.
        assert not await db.scalar(
            select(func.count())
            .select_from(ReferenceSet)
            .where(ReferenceSet.code.in_(["otp_visit_outcome", "otp_rutf_test"]))
        )

    migration = load_migration("b587906074b5")
    assert (migration.revision, migration.down_revision) == ("b587906074b5", "d4229f3cb64a")
    # Earlier OTP admissions survive a disposable downgrade and re-upgrade.
    await allow_otp(w, permissions=ALL, code="otp_visit_worker")
    child = await patient(w, name="Migration Visit", dob="2020-02-29")
    created = await w.env.client.post(
        OTP, headers=w.worker_headers, json=minimal_body(w, child["id"])
    )
    assert created.status_code == 201, created.text
    admission = created.json()

    # Below the Stage 15 Part A migration the Stage 13 lists are restored exactly.
    await w.env.migrate(PRE_D6, downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        for set_code, labels in (
            ("otp_visit_outcome", STAGE13_OUTCOMES),
            ("otp_rutf_test", STAGE13_RUTF),
        ):
            reference_set = await db.scalar(
                select(ReferenceSet).where(ReferenceSet.code == set_code)
            )
            assert reference_set.id == migration.SET_IDS[set_code]
            assert reference_set.is_system and reference_set.is_active
            values = {
                value.code: value
                for value in await db.scalars(
                    select(ReferenceValue).where(
                        ReferenceValue.reference_set_id == reference_set.id
                    )
                )
            }
            assert {code: value.label for code, value in values.items()} == labels
            assert all(migration.VALUE_IDS[(set_code, c)] == v.id for c, v in values.items())
            assert all(
                "pending current programme validation" in v.description for v in values.values()
            )
        # Stage 14 adds a Nigerian "defaulter" code in another set, so scope to this set.
        defaulter = await db.scalar(
            select(ReferenceValue.description)
            .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
            .where(ReferenceSet.code == "otp_visit_outcome", ReferenceValue.code == "defaulter")
        )
        assert (
            "Defaulter (Absent for 2 consecutive visits and confirmed by a home visit)" in defaulter
        )
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_reference_sets)
            await connection.run_sync(migration.seed_permissions)
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Permission)
                .where(Permission.code.like("otp.visits.%"))
            )
            == 3
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceValue)
                .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
                .where(ReferenceSet.code.in_(["otp_visit_outcome", "otp_rutf_test"]))
            )
            == 11
        )
        # A conflicting row is refused rather than overwritten.
        await db.execute(
            update(ReferenceValue)
            .where(ReferenceValue.code == "cured")
            .values(label="Cured (edited)")
        )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="otp_visit_outcome.cured conflicts"):
            await connection.run_sync(migration.seed_reference_sets)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ReferenceValue).where(ReferenceValue.code == "cured").values(label="C = Cured")
        )

    # The pre-Stage 14 downgrade needs the admission labelled with the earlier card version.
    await relabel_admissions(w, legacy=True)
    await w.env.migrate("d4229f3cb64a", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('otp_follow_up_visits')"))
        # Raw SQL: the current OtpAdmission model has columns this schema lacks.
        assert await db.scalar(
            text("SELECT count(*) FROM otp_admissions WHERE id = CAST(:id AS UUID)"),
            {"id": admission["id"]},
        )
        assert not await db.scalar(
            select(func.count()).select_from(Permission).where(Permission.code.like("otp.visits.%"))
        )
        assert not await db.scalar(
            select(func.count())
            .select_from(ReferenceSet)
            .where(ReferenceSet.code.in_(["otp_visit_outcome", "otp_rutf_test"]))
        )
    # Stage 14 labels pre-existing admissions with the earlier version; the Part A upgrade
    # refuses such rows, so the admission is relabelled before moving to head.
    await w.env.migrate(PRE_D6)
    await relabel_admissions(w, legacy=False)
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == HEAD

    # With real visit history the downgrade refuses rather than dropping it.
    await allow_otp(w, permissions=ALL, code="otp_visit_again")
    await record(w, admission["id"], body={"visit_date": "2025-03-17"})
    await w.env.migrate(PRE_D6, downgrade=True)
    await relabel_admissions(w, legacy=True)
    with pytest.raises(RuntimeError, match="Stage 13 downgrade refused"):
        await w.env.migrate("d4229f3cb64a", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == PRE_D6
        assert await db.scalar(text("SELECT count(*) FROM otp_follow_up_visits")) == 1
    await relabel_admissions(w, legacy=False)
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
    await check_schema_matches_models(w)
