"""Stage 14: Nigerian OTP card remap, assessments, treatments and HIV status gating."""

import json
import logging
from datetime import date, timedelta
from io import StringIO
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session
from test_locations import login
from test_otp_admissions import OTP, OTP_PERMISSIONS, allow_otp
from test_sfp import patient

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpAdmissionAssessment,
    OtpFollowUpVisit,
    OtpTreatmentRecord,
)

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
LEGACY = "et_otp_treatment_followup_card"
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
VISIT_PERMISSIONS = ["otp.visits.read", "otp.visits.create", "otp.visits.correct"]
ASSESSMENT_PERMISSIONS = [
    "otp.assessments.read",
    "otp.assessments.create",
    "otp.assessments.correct",
]
TREATMENT_PERMISSIONS = ["otp.treatments.read", "otp.treatments.create", "otp.treatments.correct"]
HIV = "otp.hiv_status.read"
NG_ALL = (
    OTP_PERMISSIONS
    + VISIT_PERMISSIONS
    + ASSESSMENT_PERMISSIONS
    + TREATMENT_PERMISSIONS
    + ["patients.read"]
)
HIV_KEYS = {"hiv_test_date", "hiv_test_result", "on_art", "on_cotrimoxazole_prophylaxis"}
NG_OUTCOMES = {
    "absent": "A = Absent",
    "defaulter": "D = Defaulter",
    "transferred_to_inpatient": "T = Transfer to inpatient",
    "refused_inpatient_care": "R = Refused inpatient care",
    "died": "X = Died",
    "recovered": "R = Recovered",
    "non_recovered": "NR = Non-recovered",
}


def ng_body(world, patient_ref, **changes):
    body = {
        "patient_id": patient_ref,
        "service_location_id": world.nodes["af"]["id"],
        "admission_date": "2025-03-03",
        "otp_registration_number": "LGA/FAC/2025/OTP/0042",
        "age_months": 26,
        "distance_to_home_hours": "1.50",
        "referral_source_code": "self_referral",
        "card_readmission": False,
        "card_relapse": True,
        "card_defaulter": False,
        "entry_category_code": "new_case",
        "entry_subtype_code": "relapse",
        "bilateral_pitting_oedema_code": "plus_plus",
        "muac_mm": 112,
        "weight_kg": "7.250",
        "height_length_cm": "71.30",
        "wfh_value": "-3.200",
        "wfh_reference_standard": "who_z_score",
        "wfh_as_recorded": "-3.2",
        "admission_criterion_oedema": True,
        "admission_criterion_muac": True,
        "admission_criterion_wfh": True,
        "community_health_worker_name": "CHW Aisha",
    }
    body.update(changes)
    return body


async def admit_ng(world, patient_ref, *, expected=201, headers=None, **changes):
    response = await world.env.client.post(
        OTP, headers=headers or world.worker_headers, json=ng_body(world, patient_ref, **changes)
    )
    assert response.status_code == expected, response.text
    return response


async def ng_admitted(world, name, *, permissions=None, code="ng_worker"):
    await allow_otp(world, permissions=permissions or NG_ALL, code=code)
    child = await patient(world, name=name)
    return child, (await admit_ng(world, child["id"])).json()


async def hiv_reader(world, *, code="hiv_reader", node="af"):
    await allow_otp(world, user=world.other.id, node=node, permissions=NG_ALL + [HIV], code=code)
    return await login(world.env, world.other.email)


def error_code(response):
    return response.json()["error"]["code"]


async def audit_details(world, prefix):
    async with world.env.database.session_factory() as db, db.begin():
        return [
            event.details
            for event in await db.scalars(
                select(AuditEvent).where(AuditEvent.event_code.like(prefix + "%"))
            )
        ]


# Admission remap -----------------------------------------------------------------------------


async def test_nigerian_admission_defaults_remaps_and_rejects_legacy(world):
    w = world
    child, created = await ng_admitted(w, "Nigerian Child")
    assert created["form_version"] == NIGERIAN
    assert created["referral_source"] == {"code": "self_referral", "label": "Self-referral"}
    assert created["entry_category"] == {"code": "new_case", "label": "New case"}
    assert created["entry_subtype"] == {"code": "relapse", "label": "Relapse"}
    assert (created["card_readmission"], created["card_relapse"], created["card_defaulter"]) == (
        False,
        True,
        False,
    )
    assert created["bilateral_pitting_oedema"] == {"code": "plus_plus", "label": "++"}
    assert created["muac_mm"] == 112
    assert (created["wfh_value"], created["wfh_reference_standard"]) == ("-3.200", "who_z_score")
    assert created["wfh_as_recorded"] == "-3.2"
    assert created["community_health_worker_name"] == "CHW Aisha"
    assert created["admission_type"] is None and created["referrer_name"] is None

    ng = await w.env.client.get(OTP, headers=w.worker_headers, params={"form_version": NIGERIAN})
    legacy = await w.env.client.get(OTP, headers=w.worker_headers, params={"form_version": LEGACY})
    assert ng.json()["total"] == 1 and ng.json()["items"][0]["form_version"] == NIGERIAN
    assert legacy.json()["total"] == 0

    other = await patient(w, name="Rejected Child", dob="2021-05-05")
    retired = await admit_ng(w, other["id"], expected=409, form_version=LEGACY)
    assert error_code(retired) == "OTP_FORM_VERSION_RETIRED"
    cases = [
        ({"referrer_name": "Volunteer"}, 400, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"admission_type_code": "new_case"}, 400, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"readmission_relapse": True}, 400, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"referral_source_code": "community_volunteer"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"entry_subtype_code": "from_stabilisation_care"}, 400, "OTP_ENTRY_CATEGORY_MISMATCH"),
        ({"entry_category_code": "relapse"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"bilateral_pitting_oedema_code": "+"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"muac_mm": "112"}, 422, None),
        ({"muac_mm": 11.2}, 422, None),
        ({"wfh_reference_standard": None}, 422, None),
        ({"wfh_value": "-1", "wfh_reference_standard": "nchs_percent_median"}, 422, None),
        ({"community_health_worker_name": "  "}, 422, None),
        ({"form_version": "et_other_card"}, 422, None),
    ]
    for changes, expected, code in cases:
        response = await admit_ng(w, other["id"], expected=expected, **changes)
        if code:
            assert error_code(response) == code, changes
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
        events = await audit_details(w, "OTP.ADMISSION_CREATED")
        assert events[0]["form_version"] == NIGERIAN
        assert "CHW Aisha" not in json.dumps(events)
        assert not {"muac_mm", "community_health_worker_name", "entry_subtype_code"} & set(
            events[0]
        )

    url = f"{OTP}/{created['id']}"
    mismatch = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": created["updated_at"],
            "entry_subtype_code": "transfer_from_other_otp",
        },
    )
    assert mismatch.status_code == 400 and error_code(mismatch) == "OTP_ENTRY_CATEGORY_MISMATCH"
    legacy_field = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "referrer_name": "Volunteer"},
    )
    assert error_code(legacy_field) == "OTP_FIELD_NOT_ON_FORM_VERSION"
    corrected = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": created["updated_at"],
            "entry_category_code": "old_case",
            "entry_subtype_code": "transfer_from_other_otp",
            "muac_mm": 114,
            "wfh_value": "-2.900",
            "wfh_reference_standard": "who_z_score",
        },
    )
    assert corrected.status_code == 200, corrected.text
    result = corrected.json()
    assert result["entry_category"]["code"] == "old_case"
    assert result["muac_mm"] == 114 and result["wfh_value"] == "-2.900"
    unpaired = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": result["updated_at"], "wfh_value": "-2.000"},
    )
    assert unpaired.status_code == 422


async def test_legacy_records_stay_readable_and_correctable_with_legacy_lists(world, monkeypatch):
    w = world
    await allow_otp(w, permissions=NG_ALL, code="legacy_worker")
    child = await patient(w, name="Legacy Child")
    # A record captured before Stage 14 (the only way to obtain one now that legacy is retired).
    monkeypatch.setattr("cmam_dhrs.modules.otp.service.RETIRED", frozenset())
    legacy = await w.env.client.post(
        OTP,
        headers=w.worker_headers,
        json={
            "form_version": LEGACY,
            "patient_id": child["id"],
            "service_location_id": w.nodes["af"]["id"],
            "admission_date": "2025-03-03",
            "referral_source_code": "community_volunteer",
            "admission_type_code": "new_case",
            "muac_mm": 113,
        },
    )
    assert legacy.status_code == 201, legacy.text
    monkeypatch.undo()
    admission = legacy.json()
    url = f"{OTP}/{admission['id']}"
    read = await w.env.client.get(url, headers=w.worker_headers)
    assert read.json()["form_version"] == LEGACY
    assert read.json()["referral_source"]["code"] == "community_volunteer"

    ok = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": admission["updated_at"], "referral_source_code": "other"},
    )
    assert ok.status_code == 200, ok.text
    token = ok.json()["updated_at"]
    for changes, code in [
        ({"referral_source_code": "self_referral"}, "OTP_REFERENCE_VALUE_INVALID"),
        ({"card_relapse": True}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"entry_category_code": "new_case"}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
    ]:
        response = await w.env.client.patch(
            url, headers=w.worker_headers, json={"expected_updated_at": token, **changes}
        )
        assert response.status_code == 400 and error_code(response) == code, changes

    visits = f"{url}/visits"
    legacy_visit = await w.env.client.post(
        visits,
        headers=w.worker_headers,
        json={"visit_date": "2025-03-10", "week_number": 1, "visit_outcome_code": "cured"},
    )
    assert legacy_visit.status_code == 201, legacy_visit.text
    assert legacy_visit.json()["form_version"] == LEGACY
    for body, code in [
        ({"visit_outcome_code": "recovered"}, "OTP_REFERENCE_VALUE_INVALID"),
        ({"rutf_test_code": "good"}, "OTP_REFERENCE_VALUE_INVALID"),
        ({"rutf_sachets_dispensed": 14}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"visit_number": 2}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
    ]:
        response = await w.env.client.post(
            visits, headers=w.worker_headers, json={"visit_date": "2025-03-11", **body}
        )
        assert response.status_code == 400 and error_code(response) == code, body

    for path, body in [
        ("assessment", {"diarrhoea": True}),
        ("treatments", {"medication_code": "amoxicillin", "given_on": "2025-03-03"}),
    ]:
        response = await w.env.client.post(f"{url}/{path}", headers=w.worker_headers, json=body)
        assert (
            response.status_code == 409 and error_code(response) == "OTP_FORM_VERSION_UNSUPPORTED"
        )


# Visit remap ---------------------------------------------------------------------------------


async def test_nigerian_visit_fields_and_outcomes_have_no_lifecycle_effect(world):
    w = world
    child, admission = await ng_admitted(w, "Visit Child")
    url = f"{OTP}/{admission['id']}/visits"
    body = {
        "visit_date": "2025-03-03",
        "visit_number": 1,
        "bilateral_pitting_oedema_code": "plus",
        "muac_mm": 113,
        "weight_kg": "7.300",
        "weight_loss": False,
        "no_weight_change": True,
        "wfh_value": "-3.100",
        "wfh_reference_standard": "who_z_score",
        "palmar_pallor_anaemia": False,
        "superficial_infection": True,
        "rutf_test_code": "good",
        "action_medication_required": True,
        "action_medication_details": "Refer for review",
        "rutf_sachets_dispensed": 14,
        "examiner_name": "A.B.",
    }
    created = await w.env.client.post(url, headers=w.worker_headers, json=body)
    assert created.status_code == 201, created.text
    visit = created.json()
    assert visit["form_version"] == NIGERIAN and visit["visit_number"] == 1
    assert visit["muac_mm"] == 113 and visit["rutf_sachets_dispensed"] == 14
    assert visit["rutf_test"] == {"code": "good", "label": "Good"}
    assert (visit["weight_loss"], visit["no_weight_change"]) == (False, True)
    assert visit["wfh_value"] == "-3.100" and visit["examiner_name"] == "A.B."
    assert visit["week_number"] is None and visit["skin_infection"] is None

    for changes, code in [
        ({"week_number": 1}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"skin_infection": True}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"other_medication": "x"}, "OTP_FIELD_NOT_ON_FORM_VERSION"),
        ({"rutf_test_code": "passed"}, "OTP_REFERENCE_VALUE_INVALID"),
        ({"visit_outcome_code": "cured"}, "OTP_REFERENCE_VALUE_INVALID"),
    ]:
        response = await w.env.client.post(
            url, headers=w.worker_headers, json={"visit_date": "2025-03-04", **changes}
        )
        assert response.status_code == 400 and error_code(response) == code, changes
    for invalid in (
        {"visit_number": 0},
        {"rutf_sachets_dispensed": -1},
        {"action_medication_details": "x" * 501},
        {"wfh_value": "-3"},
    ):
        response = await w.env.client.post(
            url, headers=w.worker_headers, json={"visit_date": "2025-03-04", **invalid}
        )
        assert response.status_code == 422, invalid

    for offset, (code, label) in enumerate(NG_OUTCOMES.items(), start=1):
        day = (date(2025, 3, 3) + timedelta(days=7 * offset)).isoformat()
        response = await w.env.client.post(
            url,
            headers=w.worker_headers,
            json={"visit_date": day, "visit_number": offset + 1, "visit_outcome_code": code},
        )
        assert response.status_code == 201, response.text
        assert response.json()["visit_outcome"] == {"code": code, "label": label}
        assert response.json()["admission"]["component_enrollment"]["status"] == "active"
        assert response.json()["admission"]["episode"]["status"] == "open"
    async with w.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        episode = await db.get(CmamEpisode, enrollment.episode_id)
        assert enrollment.ended_on is None and episode.closed_on is None
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == 8
        details = await audit_details(w, "OTP.VISIT_")
        serialized = json.dumps(details)
        assert "Refer for review" not in serialized and '"recovered"' not in serialized


# Assessments and HIV gating -----------------------------------------------------------------


async def test_assessment_record_read_correct_and_hiv_gating(world, monkeypatch):
    w = world
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if handler.formatter.__class__.__name__ == "JsonFormatter":
            monkeypatch.setattr(handler, "stream", stream)
    _, admission = await ng_admitted(w, "Assessed Child")
    url = f"{OTP}/{admission['id']}/assessment"
    missing = await w.env.client.get(url, headers=w.worker_headers)
    assert missing.status_code == 404 and error_code(missing) == "OTP_ASSESSMENT_NOT_FOUND"

    hiv_attempt = await w.env.client.post(
        url, headers=w.worker_headers, json={"diarrhoea": True, "hiv_test_result_code": "positive"}
    )
    assert hiv_attempt.status_code == 403
    assert error_code(hiv_attempt) == "OTP_HIV_STATUS_FORBIDDEN"
    assert "positive" not in hiv_attempt.text
    assert (
        await w.env.client.post(url, headers=w.worker_headers, json={"on_art": None})
    ).status_code == 403

    body = {
        "diarrhoea": True,
        "stools_per_day_code": "four_to_five",
        "appetite_code": "poor",
        "respiration_rate_per_min": 42,
        "respiration_rate_band_code": "age_12_59m_above_40",
        "temperature_c": "37.6",
        "consciousness_code": "apathetic_passive",
        "skin_changes_code": "ulcers_abscesses",
        "paracheck_code": "negative",
        "measles_given": False,
        "on_tb_therapy": False,
        "reported_problems": "Cough for a week",
    }
    created = await w.env.client.post(url, headers=w.worker_headers, json=body)
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["hiv_status_visible"] is False and not HIV_KEYS & set(view)
    assert view["form_version"] == NIGERIAN and view["admission"]["id"] == admission["id"]
    assert view["consciousness"] == {"code": "apathetic_passive", "label": "Apathetic / Passive"}
    assert view["temperature_c"] == "37.6" and view["on_tb_therapy"] is False
    again = await w.env.client.post(url, headers=w.worker_headers, json={"cough": True})
    assert again.status_code == 409 and error_code(again) == "OTP_ASSESSMENT_EXISTS"
    for invalid, status in [
        ({"stools_per_day_code": "seven"}, 400),
        ({"hiv_test_result_code": "maybe-positive"}, 403),
        ({"temperature_c": "37.25"}, 422),
        ({"respiration_rate_per_min": -1}, 422),
        ({"reported_problems": "x" * 1001}, 422),
        ({"otp_admission_id": str(uuid4())}, 422),
    ]:
        response = await w.env.client.patch(
            url,
            headers=w.worker_headers,
            json={"expected_updated_at": view["updated_at"], **invalid},
        )
        assert response.status_code == status, (invalid, response.text)
        assert "maybe" not in response.text

    reader = await hiv_reader(w)
    visible = (await w.env.client.get(url, headers=reader)).json()
    assert visible["hiv_status_visible"] is True and HIV_KEYS <= set(visible)
    assert all(visible[key] is None for key in HIV_KEYS)
    recorded = await w.env.client.patch(
        url,
        headers=reader,
        json={
            "expected_updated_at": visible["updated_at"],
            "hiv_test_date": "2025-03-03",
            "hiv_test_result_code": "positive",
            "on_art": True,
            "on_cotrimoxazole_prophylaxis": True,
        },
    )
    assert recorded.status_code == 200, recorded.text
    assert recorded.json()["hiv_test_result"] == {"code": "positive", "label": "+ve"}
    assert recorded.json()["on_art"] is True

    hidden = (await w.env.client.get(url, headers=w.worker_headers)).json()
    assert hidden["hiv_status_visible"] is False and not HIV_KEYS & set(hidden)
    erase = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": hidden["updated_at"], "on_art": None},
    )
    assert erase.status_code == 403
    stale = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": view["updated_at"], "thirsty": True},
    )
    assert stale.status_code == 409 and error_code(stale) == "OTP_ASSESSMENT_VERSION_CONFLICT"
    corrected = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": hidden["updated_at"], "thirsty": True},
    )
    assert corrected.status_code == 200 and not HIV_KEYS & set(corrected.json())

    async with w.env.database.session_factory() as db, db.begin():
        stored = await db.scalar(select(OtpAdmissionAssessment))
        assert stored.on_art is True and stored.thirsty is True
    details = await audit_details(w, "OTP.ASSESSMENT_")
    assert len(details) == 3
    hiv_only = [d for d in details if d.get("changed_fields") == []]
    assert len(hiv_only) == 1
    serialized = json.dumps(details)
    for value in ("hiv", "positive", '"on_art"', "cotrimoxazole", "Cough for a week", "37.6"):
        assert value not in serialized
    logs = stream.getvalue()
    for value in ("hiv_test", "positive", "on_art", "cotrimoxazole"):
        assert value not in logs


async def test_assessment_requires_active_enrollment_but_corrections_continue(world):
    w = world
    _, admission = await ng_admitted(w, "Ended Assessment")
    other_child = await patient(w, name="Ended Second", dob="2021-01-01")
    other = (await admit_ng(w, other_child["id"])).json()
    url = f"{OTP}/{admission['id']}/assessment"
    created = (await w.env.client.post(url, headers=w.worker_headers, json={"cough": True})).json()
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ComponentEnrollment)
            .where(
                ComponentEnrollment.id.in_(
                    [
                        UUID(admission["component_enrollment"]["id"]),
                        UUID(other["component_enrollment"]["id"]),
                    ]
                )
            )
            .values(ended_on=date(2025, 4, 1), ended_by_user_id=w.worker.id)
        )
    blocked = await w.env.client.post(
        f"{OTP}/{other['id']}/assessment", headers=w.worker_headers, json={"cough": True}
    )
    assert blocked.status_code == 409 and error_code(blocked) == "OTP_ASSESSMENT_ENROLLMENT_ENDED"
    corrected = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "cough": False},
    )
    assert corrected.status_code == 200 and corrected.json()["cough"] is False


# Treatments ----------------------------------------------------------------------------------


async def test_treatments_record_validate_and_gate_hiv_records(world):
    w = world
    _, admission = await ng_admitted(w, "Treated Child")
    url = f"{OTP}/{admission['id']}/treatments"
    visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-10", "visit_number": 2},
    )
    other_child = await patient(w, name="Other Treated", dob="2021-02-02")
    other = (await admit_ng(w, other_child["id"])).json()
    foreign_visit = await w.env.client.post(
        f"{OTP}/{other['id']}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
    )

    async def post(body, expected=201, headers=None):
        response = await w.env.client.post(url, headers=headers or w.worker_headers, json=body)
        assert response.status_code == expected, (body, response.text)
        return response

    amoxicillin = (
        await post(
            {
                "medication_code": "amoxicillin",
                "timing_code": "admission",
                "given_on": "2025-03-03",
                "dosage_as_recorded": "250 mg x3/day",
            }
        )
    ).json()
    assert amoxicillin["medication"] == {"code": "amoxicillin", "label": "Amoxicillin"}
    assert amoxicillin["dosage_as_recorded"] == "250 mg x3/day"
    assert amoxicillin["form_version"] == NIGERIAN
    deworm = (
        await post(
            {
                "medication_code": "albendazole",
                "timing_code": "second_visit",
                "given_on": "2025-03-10",
                "otp_follow_up_visit_id": visit.json()["id"],
            }
        )
    ).json()
    assert deworm["otp_follow_up_visit_id"] == visit.json()["id"]
    other_drug = (
        await post({"medication_code": "other", "given_on": "2025-03-04", "drug_name": "ORS"})
    ).json()
    assert other_drug["drug_name"] == "ORS"
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    for body, status, code in [
        (
            {"medication_code": "other", "given_on": "2025-03-04"},
            400,
            "OTP_TREATMENT_DRUG_NAME_REQUIRED",
        ),
        (
            {"medication_code": "amoxicillin", "given_on": "2025-03-04", "drug_name": "X"},
            400,
            "OTP_TREATMENT_DRUG_NAME_NOT_ALLOWED",
        ),
        (
            {"medication_code": "amoxicillin", "given_on": "2025-03-02"},
            400,
            "OTP_TREATMENT_DATE_INVALID",
        ),
        (
            {"medication_code": "amoxicillin", "given_on": tomorrow},
            400,
            "OTP_TREATMENT_DATE_INVALID",
        ),
        (
            {"medication_code": "aspirin", "given_on": "2025-03-04"},
            400,
            "OTP_REFERENCE_VALUE_INVALID",
        ),
        (
            {"medication_code": "vitamin_a", "given_on": "2025-03-04", "timing_code": "weekly"},
            400,
            "OTP_REFERENCE_VALUE_INVALID",
        ),
        (
            {
                "medication_code": "albendazole",
                "given_on": "2025-03-10",
                "otp_follow_up_visit_id": foreign_visit.json()["id"],
            },
            400,
            "OTP_TREATMENT_VISIT_INVALID",
        ),
        ({"medication_code": "art", "given_on": "2025-03-04"}, 403, "OTP_HIV_STATUS_FORBIDDEN"),
        (
            {"medication_code": "cotrimoxazole_prophylaxis", "given_on": "2025-03-04"},
            403,
            "OTP_HIV_STATUS_FORBIDDEN",
        ),
        ({"given_on": "2025-03-04"}, 422, None),
        ({"medication_code": "amoxicillin"}, 422, None),
        ({"medication_code": "amoxicillin", "given_on": "2025-03-04", "dose_mg": 250}, 422, None),
    ]:
        response = await post(body, status)
        if code:
            assert error_code(response) == code, body

    reader = await hiv_reader(w)
    art = (await post({"medication_code": "art", "given_on": "2025-03-05"}, headers=reader)).json()
    await post(
        {"medication_code": "cotrimoxazole_prophylaxis", "given_on": "2025-03-05"}, headers=reader
    )

    worker_list = (await w.env.client.get(url, headers=w.worker_headers)).json()
    assert worker_list["total"] == 3 and worker_list["hiv_status_visible"] is False
    assert {item["medication"]["code"] for item in worker_list["items"]} == {
        "amoxicillin",
        "albendazole",
        "other",
    }
    assert [item["given_on"] for item in worker_list["items"]] == [
        "2025-03-03",
        "2025-03-04",
        "2025-03-10",
    ]
    filtered = await w.env.client.get(
        url, headers=w.worker_headers, params={"medication_code": "art"}
    )
    assert filtered.json()["total"] == 0
    reader_list = (await w.env.client.get(url, headers=reader)).json()
    assert reader_list["total"] == 5 and reader_list["hiv_status_visible"] is True
    assert (await w.env.client.get(url, headers=reader, params={"medication_code": "art"})).json()[
        "total"
    ] == 1

    treatment_url = "/api/v1/otp/treatments/"
    hidden = await w.env.client.get(treatment_url + art["id"], headers=w.worker_headers)
    guessed = await w.env.client.get(treatment_url + str(uuid4()), headers=w.worker_headers)
    assert hidden.status_code == guessed.status_code == 404
    # A hidden HIV-sensitive record is indistinguishable from a missing one.
    assert error_code(hidden) == error_code(guessed) == "OTP_TREATMENT_NOT_FOUND"
    assert hidden.json()["error"]["message"] == guessed.json()["error"]["message"]
    assert (
        await w.env.client.patch(
            treatment_url + art["id"],
            headers=w.worker_headers,
            json={"expected_updated_at": art["updated_at"], "dosage_as_recorded": "x"},
        )
    ).status_code == 404
    assert (await w.env.client.get(treatment_url + art["id"], headers=reader)).status_code == 200

    to_hiv = await w.env.client.patch(
        treatment_url + amoxicillin["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": amoxicillin["updated_at"], "medication_code": "art"},
    )
    assert to_hiv.status_code == 403
    needs_name = await w.env.client.patch(
        treatment_url + amoxicillin["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": amoxicillin["updated_at"], "medication_code": "other"},
    )
    assert error_code(needs_name) == "OTP_TREATMENT_DRUG_NAME_REQUIRED"
    corrected = await w.env.client.patch(
        treatment_url + amoxicillin["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": amoxicillin["updated_at"],
            "medication_code": "other_antibiotic",
            "dosage_as_recorded": "125 mg x2/day",
            "given_on": "2025-03-04",
        },
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["medication"]["code"] == "other_antibiotic"
    stale = await w.env.client.patch(
        treatment_url + amoxicillin["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": amoxicillin["updated_at"], "dosage_as_recorded": "y"},
    )
    assert stale.status_code == 409 and error_code(stale) == "OTP_TREATMENT_VERSION_CONFLICT"
    for protected in ({"otp_admission_id": str(uuid4())}, {"medication_code": None}, {}):
        rejected = await w.env.client.patch(
            treatment_url + amoxicillin["id"],
            headers=w.worker_headers,
            json={"expected_updated_at": corrected.json()["updated_at"], **protected},
        )
        assert rejected.status_code == 422, protected

    details = await audit_details(w, "OTP.TREATMENT_")
    assert len(details) == 6
    corrected_events = [d for d in details if "changed_fields" in d]
    assert corrected_events == [
        {
            "otp_treatment_record_id": amoxicillin["id"],
            "otp_admission_id": admission["id"],
            "patient_id": admission["patient"]["id"],
            "component_enrollment_id": admission["component_enrollment"]["id"],
            "changed_fields": ["dosage_as_recorded", "given_on", "medication_code"],
        }
    ]
    serialized = json.dumps(details)
    for value in ("250 mg", "125 mg", "ORS", "amoxicillin", '"art"', "cotrimoxazole", "2025-03"):
        assert value not in serialized
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpTreatmentRecord)) == 5
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        assert enrollment.ended_on is None


# Authorization and scope ---------------------------------------------------------------------


async def test_assessment_and_treatment_permissions_and_location_scope(world):
    w = world
    _, admission = await ng_admitted(
        w,
        "Scoped Records",
        permissions=OTP_PERMISSIONS + VISIT_PERMISSIONS + ["patients.read"],
        code="no_records",
    )
    assessment = f"{OTP}/{admission['id']}/assessment"
    treatments = f"{OTP}/{admission['id']}/treatments"
    treatment_body = {"medication_code": "vitamin_a", "given_on": "2025-03-03"}
    for method, path, body in [
        ("post", assessment, {"cough": True}),
        ("get", assessment, None),
        ("post", treatments, treatment_body),
        ("get", treatments, None),
        ("get", f"/api/v1/otp/treatments/{uuid4()}", None),
    ]:
        unauthenticated = await w.env.client.request(method, path, json=body)
        assert unauthenticated.status_code == 401
    # OTP admission and visit permissions grant nothing over assessments or treatments.
    assert (
        await w.env.client.post(assessment, headers=w.worker_headers, json={"cough": True})
    ).status_code == 403
    assert (await w.env.client.get(treatments, headers=w.worker_headers)).status_code == 403
    assert (
        await w.env.client.post(treatments, headers=w.worker_headers, json=treatment_body)
    ).status_code == 403

    await allow_otp(w, permissions=NG_ALL, code="records_af")
    created = (
        await w.env.client.post(assessment, headers=w.worker_headers, json={"cough": True})
    ).json()
    treatment = (
        await w.env.client.post(treatments, headers=w.worker_headers, json=treatment_body)
    ).json()

    await allow_otp(w, user=w.other.id, node="bf", permissions=NG_ALL + [HIV], code="remote")
    remote = await login(w.env, w.other.email)
    assert (await w.env.client.get(assessment, headers=remote)).status_code == 404
    assert (await w.env.client.get(treatments, headers=remote)).status_code == 404
    assert (
        await w.env.client.get(f"/api/v1/otp/treatments/{treatment['id']}", headers=remote)
    ).status_code == 404
    assert (
        await w.env.client.patch(
            assessment,
            headers=remote,
            json={"expected_updated_at": created["updated_at"], "cough": False},
        )
    ).status_code == 404

    await allow_otp(
        w,
        user=w.other.id,
        node="af",
        permissions=["patients.read", "otp.assessments.read", "otp.treatments.read", HIV],
        code="records_reader",
    )
    reader = await login(w.env, w.other.email)
    assert (await w.env.client.get(assessment, headers=reader)).json()["hiv_status_visible"]
    assert (await w.env.client.get(treatments, headers=reader)).json()["total"] == 1
    forbidden = await w.env.client.patch(
        assessment,
        headers=reader,
        json={"expected_updated_at": created["updated_at"], "cough": False},
    )
    assert forbidden.status_code == 403
    # HIV permission at another site does not reveal HIV fields here.
    await allow_otp(w, user=w.worker.id, node="bf", permissions=[HIV], code="hiv_elsewhere")
    worker_view = (await w.env.client.get(assessment, headers=w.worker_headers)).json()
    assert worker_view["hiv_status_visible"] is False and not HIV_KEYS & set(worker_view)


# Audit rollback ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "event_code", "model"),
    [
        ("assessment", EventCode.OTP_ASSESSMENT_CREATED, OtpAdmissionAssessment),
        ("treatments", EventCode.OTP_TREATMENT_CREATED, OtpTreatmentRecord),
    ],
)
@pytest.mark.parametrize("failure", ["audit", "persistence"])
async def test_record_failure_rolls_back(
    world, monkeypatch, request, kind, event_code, model, failure
):
    w = world
    _, admission = await ng_admitted(w, f"Rollback {kind} {failure}")
    if failure == "audit":
        original = AuditService.record_event

        async def fail_event(self, code, **kwargs):
            if code == event_code:
                raise RuntimeError("synthetic Stage 14 audit failure")
            return await original(self, code, **kwargs)

        monkeypatch.setattr(AuditService, "record_event", fail_event)
    else:

        def fail_flush(session, _flush_context, _instances):
            if any(isinstance(instance, model) for instance in session.new):
                raise RuntimeError("synthetic Stage 14 persistence failure")

        event.listen(Session, "before_flush", fail_flush)
        request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_flush))
    body = (
        {"cough": True}
        if kind == "assessment"
        else {"medication_code": "vitamin_a", "given_on": "2025-03-03"}
    )
    response = await w.env.client.post(
        f"{OTP}/{admission['id']}/{kind}", headers=w.worker_headers, json=body
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(model)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code == event_code.value)
            )
            == 0
        )


async def test_correction_audit_failures_roll_back(world, monkeypatch):
    w = world
    _, admission = await ng_admitted(w, "Correction Rollback")
    assessment_url = f"{OTP}/{admission['id']}/assessment"
    assessment = (
        await w.env.client.post(assessment_url, headers=w.worker_headers, json={"cough": True})
    ).json()
    treatment = (
        await w.env.client.post(
            f"{OTP}/{admission['id']}/treatments",
            headers=w.worker_headers,
            json={"medication_code": "vitamin_a", "given_on": "2025-03-03"},
        )
    ).json()
    original = AuditService.record_event

    async def fail_event(self, code, **kwargs):
        if code in (EventCode.OTP_ASSESSMENT_CORRECTED, EventCode.OTP_TREATMENT_CORRECTED):
            raise RuntimeError("synthetic Stage 14 correction audit failure")
        return await original(self, code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    failed = await w.env.client.patch(
        assessment_url,
        headers=w.worker_headers,
        json={"expected_updated_at": assessment["updated_at"], "cough": False},
    )
    assert failed.status_code == 500
    failed = await w.env.client.patch(
        f"/api/v1/otp/treatments/{treatment['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": treatment["updated_at"], "dosage_as_recorded": "1 capsule"},
    )
    assert failed.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        assert (await db.scalar(select(OtpAdmissionAssessment))).cough is True
        assert (await db.scalar(select(OtpTreatmentRecord))).dosage_as_recorded is None
