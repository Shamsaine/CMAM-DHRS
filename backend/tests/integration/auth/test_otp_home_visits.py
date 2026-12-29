"""Stage 17 E: OTP home visits (P25-P28). Requests, one-step records, results, cancellation,
correction, reads, contact on the detail only, and hints that perform nothing."""

import asyncio
import itertools
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from test_otp_admissions import OTP, allow_otp, otp_body
from test_otp_attendance import ALL
from test_otp_exits import admitted, error_code, events, record_exit
from test_transfers import act, send, sites

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.cmam.models import ComponentEnrollment
from cmam_dhrs.modules.otp.models import OtpExitRecord, OtpHomeVisit
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
HOME_VISITS = "/api/v1/otp/home-visits"
PATIENTS = "/api/v1/patients"
AUDIT_KEYS = {"otp_home_visit_id", "otp_admission_id", "patient_id", "component_enrollment_id"}
RESULT = {
    "visited_on": "2025-03-26",
    "visited_by_name_as_recorded": "CV Aisha",
    "child_status": "alive",
    "findings_as_recorded": "Mother was at the farm",
    "agreed_plan_as_recorded": "Return on Monday",
}
PHONES = itertools.count(1000)
# Never in home-visit audit metadata.
FORBIDDEN_IN_AUDIT = (
    "alive",
    "died",
    "not_known",
    "requested",
    "completed",
    "cancelled",
    "absenteeism",
    "migration",
    "death_of_child",
    "CV Aisha",
    "farm",
    "Monday",
    "2025-03-26",
    "+234",
)


def url(admission_id):
    return f"{OTP}/{admission_id}/home-visits"


async def request(w, admission_id, *, expected=201, headers=None, **body):
    payload = {"requested_on": "2025-03-25", "reason_codes": ["absenteeism"], **body}
    response = await w.env.client.post(
        url(admission_id), headers=headers or w.worker_headers, json=payload
    )
    assert response.status_code == expected, response.text
    return response


async def result(w, home_visit_id, *, expected=200, headers=None, **body):
    response = await w.env.client.post(
        f"{HOME_VISITS}/{home_visit_id}/result",
        headers=headers or w.worker_headers,
        json={**RESULT, **body},
    )
    assert response.status_code == expected, response.text
    return response


async def correct(w, visit, *, expected=200, **changes):
    response = await w.env.client.patch(
        f"{HOME_VISITS}/{visit['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": visit["updated_at"], **changes},
    )
    assert response.status_code == expected, response.text
    return response


async def with_caregiver(w):
    """A child with a primary caregiver and a unique phone number, admitted to OTP."""
    index = next(PHONES)
    response = await w.env.client.post(
        PATIENTS,
        headers=w.headers,
        json={
            "first_name": "Hauwa",
            "last_name": f"Musa{index}",
            "date_of_birth": f"2021-{1 + index % 12:02d}-{1 + index % 27:02d}",
            "registration_location_id": w.nodes["af"]["id"],
            "primary_caregiver": {
                "first_name": "Zainab",
                "last_name": "Musa",
                "phone_number": f"+234 803 000 {index}",
            },
        },
    )
    assert response.status_code == 201, response.text
    child = response.json()
    admission = await w.env.client.post(
        OTP, headers=w.worker_headers, json=otp_body(w, child["id"])
    )
    assert admission.status_code == 201, admission.text
    return child, admission.json(), f"+234 803 000 {index}"


def assert_safe(details):
    serialized = str(sorted(details.items())).lower()
    for value in FORBIDDEN_IN_AUDIT:
        assert value.lower() not in serialized, value


# Request, result, cancel ---------------------------------------------------------------------


async def test_request_then_result_with_contact_on_detail_only(world):
    w = world
    await allow_otp(w, permissions=ALL)
    child, admission, phone = await with_caregiver(w)
    created = (
        await request(
            w,
            admission["id"],
            reason_codes=["absenteeism", "not_progressing"],
            request_note_as_recorded="Absent twice",
            assigned_to_name_as_recorded="CV Aisha",
        )
    ).json()
    assert created["status"] == "requested"
    assert [reason["code"] for reason in created["reasons"]] == ["absenteeism", "not_progressing"]
    assert created["visited_on"] is None and created["closed_by_user_id"] is None
    assert created["requested_by_user_id"] == str(w.worker.id)
    assert created["primary_caregiver"] == {
        "first_name": "Zainab",
        "middle_name": None,
        "last_name": "Musa",
        "phone_number": phone,
    }
    assert created["enrollment_status"] == "active" and created["hints"] == []
    assert created["patient_id"] == child["id"]
    recorded = await events(w, EventCode.OTP_HOME_VISIT_RECORDED, created["id"])
    assert len(recorded) == 1 and recorded[0].category == "otp"
    assert recorded[0].resource_type == "otp_home_visit"
    assert set(recorded[0].details) == AUDIT_KEYS
    assert_safe(recorded[0].details)

    listed = (await w.env.client.get(HOME_VISITS, headers=w.worker_headers)).json()
    assert listed["total"] == 1
    assert "primary_caregiver" not in listed["items"][0]
    assert phone not in str(listed) and "Zainab" not in str(listed)
    for_admission = (await w.env.client.get(url(admission["id"]), headers=w.worker_headers)).json()
    assert [item["id"] for item in for_admission["items"]] == [created["id"]]
    assert phone not in str(for_admission)

    done = (await result(w, created["id"], absence_reason_codes=["migration", "distance"])).json()
    assert done["status"] == "completed" and done["child_status"] == "alive"
    assert done["closed_by_user_id"] == str(w.worker.id)
    assert [reason["code"] for reason in done["absence_reasons"]] == ["migration", "distance"]
    updated = await events(w, EventCode.OTP_HOME_VISIT_UPDATED, created["id"])
    assert len(updated) == 1 and set(updated[0].details) == AUDIT_KEYS
    assert_safe(updated[0].details)
    detail = await w.env.client.get(f"{HOME_VISITS}/{created['id']}", headers=w.worker_headers)
    assert detail.status_code == 200 and detail.json() == done
    # The result changes nothing else: no exit, no enrollment end, no visit, no Patient update.
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitRecord)) == 0
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        assert enrollment.ended_on is None
    assert await events(w, EventCode.PATIENT_UPDATED) == []
    assert await events(w, EventCode.OTP_VISIT_CREATED) == []
    # A second result is refused, and the visit can be requested again.
    again = await result(w, created["id"], expected=409)
    assert error_code(again) == "OTP_HOME_VISIT_STATUS_INVALID"
    await request(w, admission["id"], requested_on="2025-03-27")


async def test_one_open_request_per_admission_and_concurrent_requests(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    first = (await request(w, admission["id"])).json()
    duplicate = await request(w, admission["id"], expected=409)
    assert error_code(duplicate) == "OTP_HOME_VISIT_ALREADY_REQUESTED"
    # A visit already made may still be recorded in one step.
    one_step = await request(w, admission["id"], **RESULT)
    assert one_step.json()["status"] == "completed"
    cancelled = await w.env.client.post(
        f"{HOME_VISITS}/{first['id']}/cancel",
        headers=w.worker_headers,
        json={"cancelled_on": "2025-03-26", "cancellation_reason_as_recorded": "Child came back"},
    )
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled" and body["cancelled_on"] == "2025-03-26"
    again = await w.env.client.post(
        f"{HOME_VISITS}/{first['id']}/cancel",
        headers=w.worker_headers,
        json={"cancelled_on": "2025-03-26", "cancellation_reason_as_recorded": "Again"},
    )
    assert again.status_code == 409 and error_code(again) == "OTP_HOME_VISIT_STATUS_INVALID"
    late_result = await result(w, first["id"], expected=409)
    assert error_code(late_result) == "OTP_HOME_VISIT_STATUS_INVALID"
    # Concurrent requests: exactly one succeeds.
    _, second = await admitted(w)
    responses = await asyncio.gather(
        *(
            w.env.client.post(
                url(second["id"]),
                headers=w.worker_headers,
                json={"requested_on": "2025-03-25", "reason_codes": ["defaulting"]},
            )
            for _ in range(3)
        )
    )
    assert sorted(response.status_code for response in responses) == [201, 409, 409]
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OtpHomeVisit)
                .where(OtpHomeVisit.otp_admission_id == UUID(second["id"]))
            )
            == 1
        )


async def test_validation_refuses_without_side_effects(world):
    w = await sites(world, origin=ALL + ["transfers.create", "transfers.read"])
    _, admission = await admitted(w)
    _, other = await admitted(w)
    foreign_visit = await w.env.client.post(
        f"{OTP}/{other['id']}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
    )
    other_slip = (await send(w, other["id"])).json()
    tomorrow = (utc_now().date() + timedelta(days=1)).isoformat()
    cases = [
        ({"requested_on": "2025-03-02"}, 400, "OTP_HOME_VISIT_DATE_INVALID"),
        ({"requested_on": tomorrow}, 400, "OTP_HOME_VISIT_DATE_INVALID"),
        ({**RESULT, "visited_on": "2025-03-24"}, 400, "OTP_HOME_VISIT_DATE_INVALID"),
        ({**RESULT, "visited_on": tomorrow}, 400, "OTP_HOME_VISIT_DATE_INVALID"),
        ({"reason_codes": ["cured"]}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"reason_codes": ["migration"]}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({**RESULT, "absence_reason_codes": ["absenteeism"]}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        (
            {**RESULT, "absence_reason_codes": ["death_of_child"]},
            400,
            "OTP_HOME_VISIT_REASON_INVALID",
        ),
        ({"component_transfer_id": other_slip["id"]}, 400, "OTP_HOME_VISIT_LINK_INVALID"),
        ({"component_transfer_id": str(uuid4())}, 400, "OTP_HOME_VISIT_LINK_INVALID"),
        (
            {"otp_follow_up_visit_id": foreign_visit.json()["id"]},
            400,
            "OTP_HOME_VISIT_LINK_INVALID",
        ),
        ({"reason_codes": []}, 422, None),
        ({"reason_codes": None}, 422, None),
        ({"visited_on": "2025-03-26"}, 422, None),
        ({"child_status": "died"}, 422, None),
        ({**RESULT, "child_status": "missing"}, 422, None),
        ({"status": "completed"}, 422, None),
        ({"otp_admission_id": str(uuid4())}, 422, None),
        ({"requested_by_user_id": str(uuid4())}, 422, None),
        ({"request_note_as_recorded": "x" * 1001}, 422, None),
        ({"request_note_as_recorded": "   "}, 422, None),
        ({"assigned_to_name_as_recorded": "a\x00b"}, 422, None),
        ({"caregiver_phone": "+234"}, 422, None),
        ({"address": "Plot 4"}, 422, None),
    ]
    for changes, expected, code in cases:
        response = await request(w, admission["id"], expected=expected, **changes)
        if code:
            assert error_code(response) == code, changes
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpHomeVisit)) == 0
    assert await events(w, EventCode.OTP_HOME_VISIT_RECORDED) == []
    # death_of_child is allowed with child_status died; links to own records are accepted.
    own_visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-10", "visit_outcome_code": "absent"},
    )
    own_slip = (await send(w, admission["id"], transfer_date="2025-03-27")).json()
    linked = await request(
        w,
        admission["id"],
        **{**RESULT, "visited_on": "2025-03-28", "child_status": "died"},
        requested_on="2025-03-28",
        absence_reason_codes=["death_of_child"],
        otp_follow_up_visit_id=own_visit.json()["id"],
        component_transfer_id=own_slip["id"],
    )
    assert linked.json()["component_transfer_id"] == own_slip["id"]


async def test_any_admission_state_may_have_a_home_visit(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    await record_exit(w, admission["id"], exit_category_code="defaulter", exit_date="2025-03-24")
    created = (await request(w, admission["id"], reason_codes=["defaulting"])).json()
    assert created["enrollment_status"] == "ended"
    async with w.env.database.session_factory() as db, db.begin():
        record = await db.scalar(select(OtpExitRecord))
        assert record.exit_date.isoformat() == "2025-03-24"


# Hints ---------------------------------------------------------------------------------------


async def test_died_hints_name_the_next_record_and_perform_nothing(world):
    w = await sites(
        world, origin=ALL + ["transfers.create", "transfers.read", "transfers.record_outcome"]
    )
    died = {**RESULT, "child_status": "died"}
    _, active = await admitted(w)
    hint = (await request(w, active["id"], **died)).json()["hints"]
    assert [item["code"] for item in hint] == ["RECORD_OTP_EXIT_DIED"]

    _, moving = await admitted(w)
    slip = (await send(w, moving["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
    hint = (
        await request(
            w, moving["id"], **{**died, "visited_on": "2025-03-28"}, requested_on="2025-03-28"
        )
    ).json()["hints"]
    assert [item["code"] for item in hint] == ["RECORD_DEATH_IN_TRANSIT"]

    _, defaulted = await admitted(w)
    await record_exit(w, defaulted["id"], exit_category_code="defaulter", exit_date="2025-03-24")
    hint = (await request(w, defaulted["id"], **died)).json()["hints"]
    assert [item["code"] for item in hint] == ["RECORD_DEATH_REPORT"]

    _, recovered = await admitted(w)
    await record_exit(w, recovered["id"], exit_date="2025-03-24")
    assert (await request(w, recovered["id"], **died)).json()["hints"] == []
    alive = (await request(w, active["id"], **RESULT)).json()
    assert alive["hints"] == []
    # Nothing was performed: no exit for the active child, the transfer is unchanged.
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OtpExitRecord)
                .where(OtpExitRecord.otp_admission_id == UUID(active["id"]))
            )
            == 0
        )
    status = (
        await w.env.client.get(f"/api/v1/transfers/{slip['id']}", headers=w.worker_headers)
    ).json()["status"]
    assert status == "not_arrived"
    # Hints are computed on read and never reach the audit trail.
    for audit in await events(w, EventCode.OTP_HOME_VISIT_RECORDED):
        assert "hint" not in str(audit.details).lower()


# Correction ----------------------------------------------------------------------------------


async def test_correction_is_optimistic_bounded_and_audits_field_names(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    created = (await request(w, admission["id"])).json()
    stale = {**created, "updated_at": "2025-01-01T00:00:00+00:00"}
    conflict = await correct(w, stale, expected=409, request_note_as_recorded="x")
    assert error_code(conflict) == "OTP_HOME_VISIT_VERSION_CONFLICT"
    for changes, expected, code in (
        ({"child_status": "alive"}, 400, "OTP_HOME_VISIT_FIELD_NOT_ALLOWED"),
        ({"cancelled_on": "2025-03-26"}, 400, "OTP_HOME_VISIT_FIELD_NOT_ALLOWED"),
        ({"absence_reason_codes": ["migration"]}, 400, "OTP_HOME_VISIT_FIELD_NOT_ALLOWED"),
        ({"requested_on": "2025-03-01"}, 400, "OTP_HOME_VISIT_DATE_INVALID"),
        ({"requested_on": None}, 422, None),
        ({"reason_codes": None}, 422, None),
        ({"status": "completed"}, 422, None),
        ({"otp_admission_id": str(uuid4())}, 422, None),
        ({}, 422, None),
    ):
        response = await correct(w, created, expected=expected, **changes)
        if code:
            assert error_code(response) == code, changes
    fixed = (
        await correct(
            w,
            created,
            reason_codes=["defaulting", "absenteeism"],
            request_note_as_recorded="Two absences",
        )
    ).json()
    assert [reason["code"] for reason in fixed["reasons"]] == ["absenteeism", "defaulting"]
    corrected = await events(w, EventCode.OTP_HOME_VISIT_CORRECTED, created["id"])
    assert len(corrected) == 1
    assert corrected[0].details["changed_fields"] == ["reason_codes", "request_note_as_recorded"]
    assert set(corrected[0].details) == AUDIT_KEYS | {"changed_fields"}
    # An unchanged correction writes no event.
    same = (await correct(w, fixed, request_note_as_recorded="Two absences")).json()
    assert same["updated_at"] == fixed["updated_at"]
    assert len(await events(w, EventCode.OTP_HOME_VISIT_CORRECTED, created["id"])) == 1
    done = (await result(w, created["id"])).json()
    blank = await correct(w, done, expected=400, visited_by_name_as_recorded=None)
    assert error_code(blank) == "OTP_HOME_VISIT_FIELD_NOT_ALLOWED"
    status = (
        await correct(w, done, child_status="died", absence_reason_codes=["death_of_child"])
    ).json()
    assert status["child_status"] == "died"
    assert [reason["code"] for reason in status["absence_reasons"]] == ["death_of_child"]
    reverted = await correct(w, status, expected=400, child_status="alive")
    assert error_code(reverted) == "OTP_HOME_VISIT_REASON_INVALID"
    events_list = await events(w, EventCode.OTP_HOME_VISIT_CORRECTED, created["id"])
    assert events_list[-1].details["changed_fields"] == ["absence_reason_codes", "child_status"]
    for audit in events_list:
        assert_safe(audit.details)


async def test_reads_filters_and_scope(world, account_factory):
    from test_locations import login

    w = world
    await allow_otp(w, permissions=ALL)
    _, first = await admitted(w)
    _, second = await admitted(w)
    a = (await request(w, first["id"], reason_codes=["missing_patient"])).json()
    b = (await request(w, second["id"], requested_on="2025-03-20", **RESULT)).json()

    async def ids(**params):
        response = await w.env.client.get(HOME_VISITS, headers=w.worker_headers, params=params)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    assert await ids() == [a["id"], b["id"]]
    assert await ids(status="requested") == [a["id"]]
    assert await ids(status="completed") == [b["id"]]
    assert await ids(reason_code="missing_patient") == [a["id"]]
    assert await ids(requested_from="2025-03-21") == [a["id"]]
    assert await ids(requested_to="2025-03-21") == [b["id"]]
    assert await ids(service_location_id=w.nodes["bf"]["id"]) == []
    for params in (
        {"status": "lost"},
        {"requested_from": "2025-03-22", "requested_to": "2025-03-21"},
    ):
        response = await w.env.client.get(HOME_VISITS, headers=w.worker_headers, params=params)
        assert response.status_code == 422
    remote = await account_factory("remote_hv@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="remote_hv")
    remote_headers = await login(w.env, remote.email)
    listed = await w.env.client.get(HOME_VISITS, headers=remote_headers)
    assert listed.json()["total"] == 0
    hidden = await w.env.client.get(f"{HOME_VISITS}/{a['id']}", headers=remote_headers)
    absent = await w.env.client.get(f"{HOME_VISITS}/{uuid4()}", headers=remote_headers)
    assert hidden.status_code == absent.status_code == 404
    assert error_code(hidden) == error_code(absent) == "OTP_HOME_VISIT_NOT_FOUND"
    # Reads write no audit event.
    assert len(await events(w, EventCode.OTP_HOME_VISIT_RECORDED)) == 2


async def test_openapi_lists_home_visit_routes_and_no_delete(world):
    schema = (await world.env.client.get("/openapi.json")).json()
    paths = schema["paths"]
    expected = {
        "/api/v1/otp/follow-up-list": {"get"},
        "/api/v1/otp/admissions/{admission_id}/absences": {"post"},
        "/api/v1/otp/admissions/{admission_id}/attendance": {"get"},
        "/api/v1/otp/admissions/{admission_id}/home-visits": {"get", "post"},
        "/api/v1/otp/home-visits": {"get"},
        "/api/v1/otp/home-visits/{home_visit_id}": {"get", "patch"},
        "/api/v1/otp/home-visits/{home_visit_id}/result": {"post"},
        "/api/v1/otp/home-visits/{home_visit_id}/cancel": {"post"},
        "/api/v1/otp/defaulters": {"get"},
        "/api/v1/otp/exits/{exit_id}/death-report": {"post", "patch"},
        "/api/v1/otp/exits/{exit_id}/death-report/withdraw": {"post"},
        "/api/v1/otp/guidance/follow-up": {"get"},
    }
    for path, methods in expected.items():
        assert set(paths[path]) & {"get", "post", "patch", "put", "delete"} == methods, path
    assert not any("delete" in operations for operations in paths.values())
    for name in (
        "OtpHomeVisitCreate",
        "OtpHomeVisitResult",
        "OtpHomeVisitCancel",
        "OtpHomeVisitCorrection",
        "OtpAbsenceCreate",
        "OtpDeathReportCreate",
        "OtpDeathReportCorrection",
        "OtpDeathReportWithdrawal",
    ):
        assert schema["components"]["schemas"][name].get("additionalProperties") is False, name
    listed = schema["components"]["schemas"]["OtpHomeVisitListItem"]["properties"]
    assert "primary_caregiver" not in listed and "phone_number" not in str(listed)


async def test_home_visit_after_death_and_for_a_return_from_the_sc(world):
    from test_transfers import return_to_otp, sent_to_sc

    origin = ALL + ["transfers.create", "transfers.read", "transfers.record_outcome"]
    w = await sites(world, origin=origin)
    _, died = await admitted(w)
    await record_exit(w, died["id"], exit_category_code="died", exit_date="2025-03-24")
    after_death = (await request(w, died["id"], reason_codes=["death"])).json()
    assert after_death["enrollment_status"] == "ended"
    # A return from the SC is linked through its parent transfer to this admission.
    _, admission, to_sc = await sent_to_sc(w)
    back = (await return_to_otp(w, to_sc["id"])).json()
    linked = (
        await request(
            w,
            admission["id"],
            requested_on="2025-04-02",
            reason_codes=["recent_transfer"],
            component_transfer_id=back["id"],
        )
    ).json()
    assert linked["component_transfer_id"] == back["id"]
    hint = (await result(w, linked["id"], visited_on="2025-04-03", child_status="died")).json()[
        "hints"
    ]
    assert [item["code"] for item in hint] == ["RECORD_DEATH_IN_TRANSIT"]
    # A cancelled transfer cannot be linked.
    _, other = await admitted(w)
    cancelled = (await send(w, other["id"])).json()
    await act(
        w,
        cancelled["id"],
        "cancel",
        {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "Stayed"},
    )
    refused = await request(w, other["id"], expected=400, component_transfer_id=cancelled["id"])
    assert error_code(refused) == "OTP_HOME_VISIT_LINK_INVALID"
