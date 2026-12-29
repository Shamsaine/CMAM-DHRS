"""Stage 17 F: defaulter confirmation (P23), death reports on defaulter exits (P24) and the
defaulter list. Staff record both facts; nothing changes the exit, Episode or Patient."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from test_locations import login
from test_otp_admissions import OTP, allow_otp, otp_body
from test_otp_attendance import ALL, absence
from test_otp_exits import EXITS, admitted, error_code, events, record_exit
from test_otp_home_visits import RESULT, request
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.cmam.models import CmamEpisode
from cmam_dhrs.modules.otp.models import OtpExitFollowUpReport, OtpExitRecord
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
DEFAULTERS = "/api/v1/otp/defaulters"
REPORT_KEYS = {
    "otp_exit_follow_up_report_id",
    "otp_exit_record_id",
    "otp_admission_id",
    "patient_id",
}
FORBIDDEN_IN_AUDIT = ("died", "death", "2025-03-2", "Malaria", "Wrong child", "defaulter")


async def defaulted(w, *, confirmed_on=None, headers=None):
    """A child absent three times and recorded as a defaulter on the third absence."""
    child, admission = await admitted(w, headers=headers)
    for day in ("2025-03-10", "2025-03-17", "2025-03-24"):
        await absence(w, admission["id"], day, headers=headers)
    body = {"exit_category_code": "defaulter", "exit_date": "2025-03-24"}
    if confirmed_on is not None:
        body["defaulter_confirmed_on"] = confirmed_on
    created = await record_exit(w, admission["id"], headers=headers, **body)
    return child, admission, created.json()


def report_url(exit_id, suffix=""):
    return f"{EXITS}/{exit_id}/death-report{suffix}"


async def report(w, exit_id, *, expected=201, headers=None, **body):
    response = await w.env.client.post(
        report_url(exit_id),
        headers=headers or w.worker_headers,
        json={"learned_on": "2025-04-02", **body},
    )
    assert response.status_code == expected, response.text
    return response


def assert_safe(details):
    serialized = str(sorted(details.items())).lower()
    for value in FORBIDDEN_IN_AUDIT:
        assert value.lower() not in serialized, value


# Confirmation --------------------------------------------------------------------------------


async def test_defaulter_confirmation_is_staff_recorded_and_bounded(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission, record = await defaulted(w, confirmed_on="2025-03-26")
    assert record["defaulter_confirmed_on"] == "2025-03-26"
    assert record["defaulter_confirmation"] == "confirmed"
    _, _, unconfirmed = await defaulted(w)
    assert unconfirmed["defaulter_confirmed_on"] is None
    assert unconfirmed["defaulter_confirmation"] == "unconfirmed"
    # Only on a defaulter exit; not in the future; not before the last attendance.
    _, other = await admitted(w)
    tomorrow = (utc_now().date() + timedelta(days=1)).isoformat()
    for body, code in (
        (
            {"exit_category_code": "recovered", "defaulter_confirmed_on": "2025-03-26"},
            "OTP_EXIT_FIELD_NOT_ALLOWED",
        ),
        (
            {"exit_category_code": "defaulter", "defaulter_confirmed_on": tomorrow},
            "OTP_EXIT_CONFIRMATION_DATE_INVALID",
        ),
        (
            {"exit_category_code": "defaulter", "defaulter_confirmed_on": "2025-03-01"},
            "OTP_EXIT_CONFIRMATION_DATE_INVALID",
        ),
    ):
        response = await record_exit(w, other["id"], expected=400, **body)
        assert error_code(response) == code, body
    # A home visit result never fills it.
    await request(w, admission["id"], **RESULT)
    _, _, plain = await defaulted(w)
    await request(w, plain["otp_admission_id"], **RESULT)
    again = await w.env.client.get(f"{EXITS}/{plain['id']}", headers=w.worker_headers)
    assert again.json()["defaulter_confirmed_on"] is None
    # Corrected through the exit PATCH, with changed field names only.
    corrected = await w.env.client.patch(
        f"{EXITS}/{plain['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": again.json()["updated_at"],
            "defaulter_confirmed_on": "2025-03-25",
        },
    )
    assert corrected.status_code == 200, corrected.text
    audit = await events(w, EventCode.OTP_EXIT_CORRECTED, plain["id"])
    assert audit[-1].details["changed_fields"] == ["defaulter_confirmed_on"]
    assert "2025-03-25" not in str(audit[-1].details)


# Death reports -------------------------------------------------------------------------------


async def test_death_report_changes_no_exit_episode_or_patient(world):
    w = world
    await allow_otp(w, permissions=ALL)
    child, admission, record = await defaulted(w)
    async with w.env.database.session_factory() as db, db.begin():
        patient_before = (await db.get(Patient, UUID(child["id"]))).updated_at
        episode_before = (await db.get(CmamEpisode, UUID(admission["episode"]["id"]))).closed_on
    visit = (await request(w, admission["id"], **{**RESULT, "child_status": "died"})).json()
    detail = (
        await report(
            w,
            record["id"],
            died_on="2025-03-20",
            cause_of_death_as_recorded="Malaria",
            otp_home_visit_id=visit["id"],
        )
    ).json()
    death = detail["death_report"]
    assert death["learned_on"] == "2025-04-02" and death["died_on"] == "2025-03-20"
    assert death["otp_home_visit_id"] == visit["id"] and death["withdrawn_on"] is None
    # The exit stays a defaulter exit with its date; the death may precede the exit date.
    assert detail["exit_category"]["code"] == "defaulter" and detail["exit_date"] == "2025-03-24"
    async with w.env.database.session_factory() as db, db.begin():
        assert (await db.get(Patient, UUID(child["id"]))).updated_at == patient_before
        episode = await db.get(CmamEpisode, UUID(admission["episode"]["id"]))
        assert episode.closed_on == episode_before
    recorded = await events(w, EventCode.OTP_EXIT_FOLLOW_UP_RECORDED)
    assert len(recorded) == 1 and recorded[0].resource_type == "otp_exit_follow_up_report"
    assert set(recorded[0].details) == REPORT_KEYS
    assert_safe(recorded[0].details)
    assert await events(w, EventCode.OTP_EXIT_CORRECTED) == []
    # A second report is refused; the exit's category and date are locked while it is active.
    duplicate = await report(w, record["id"], expected=409)
    assert error_code(duplicate) == "OTP_EXIT_FOLLOW_UP_EXISTS"
    exit_detail = (
        await w.env.client.get(f"{EXITS}/{record['id']}", headers=w.worker_headers)
    ).json()
    for change in (
        {"exit_category_code": "died"},
        {"exit_date": "2025-03-25"},
        {"defaulter_confirmed_on": "2025-03-25"},
    ):
        locked = await w.env.client.patch(
            f"{EXITS}/{record['id']}",
            headers=w.worker_headers,
            json={"expected_updated_at": exit_detail["updated_at"], **change},
        )
        assert locked.status_code == 409 and error_code(locked) == "OTP_EXIT_FOLLOW_UP_ACTIVE"
    # Other exit fields stay correctable.
    reason = await w.env.client.patch(
        f"{EXITS}/{record['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": exit_detail["updated_at"], "default_reason_as_recorded": "x"},
    )
    assert reason.status_code == 200, reason.text
    # The home visit cited by the report keeps child_status "died".
    current = (
        await w.env.client.get(f"/api/v1/otp/home-visits/{visit['id']}", headers=w.worker_headers)
    ).json()
    kept = await w.env.client.patch(
        f"/api/v1/otp/home-visits/{visit['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": current["updated_at"], "child_status": "alive"},
    )
    assert kept.status_code == 409 and error_code(kept) == "OTP_HOME_VISIT_FIELD_NOT_ALLOWED"
    # The history marks the report; the hint for this home visit is gone.
    history = (
        await w.env.client.get(
            f"/api/v1/otp/patients/{child['id']}/admissions-history", headers=w.worker_headers
        )
    ).json()
    assert history["items"][0]["exit"]["death_reported"] is True
    assert current["hints"] == []


async def test_death_report_refusals(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, recovered = await admitted(w)
    exit_id = (await record_exit(w, recovered["id"])).json()["id"]
    not_defaulter = await report(w, exit_id, expected=409)
    assert error_code(not_defaulter) == "OTP_EXIT_FOLLOW_UP_NOT_ALLOWED"
    _, _, confirmed = await defaulted(w, confirmed_on="2025-03-26")
    alive = await report(w, confirmed["id"], expected=409)
    assert error_code(alive) == "OTP_EXIT_FOLLOW_UP_NOT_ALLOWED"
    _, admission, record = await defaulted(w)
    _, other = await admitted(w)
    foreign = (await request(w, other["id"], **{**RESULT, "child_status": "died"})).json()
    living = (await request(w, admission["id"], **RESULT)).json()
    tomorrow = (utc_now().date() + timedelta(days=1)).isoformat()
    for body, expected, code in (
        ({"learned_on": tomorrow}, 400, "OTP_EXIT_FOLLOW_UP_DATE_INVALID"),
        ({"learned_on": "2025-03-23"}, 400, "OTP_EXIT_FOLLOW_UP_DATE_INVALID"),
        ({"died_on": "2025-04-03"}, 400, "OTP_EXIT_FOLLOW_UP_DATE_INVALID"),
        ({"died_on": "2025-03-02"}, 400, "OTP_EXIT_FOLLOW_UP_DATE_INVALID"),
        ({"otp_home_visit_id": foreign["id"]}, 400, "OTP_EXIT_FOLLOW_UP_HOME_VISIT_INVALID"),
        ({"otp_home_visit_id": living["id"]}, 400, "OTP_EXIT_FOLLOW_UP_HOME_VISIT_INVALID"),
        ({"otp_home_visit_id": str(uuid4())}, 400, "OTP_EXIT_FOLLOW_UP_HOME_VISIT_INVALID"),
        ({"learned_on": None}, 422, None),
        ({"cause_of_death_as_recorded": "   "}, 422, None),
        ({"exit_category_code": "died"}, 422, None),
        ({"withdrawn_on": "2025-04-03"}, 422, None),
    ):
        response = await report(w, record["id"], expected=expected, **body)
        if code:
            assert error_code(response) == code, body
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitFollowUpReport)) == 0
    # A later OTP admission (the child came back) refuses the report, revealing nothing.
    child, readmit, again = await defaulted(w)
    second = await w.env.client.post(
        OTP,
        headers=w.worker_headers,
        json=otp_body(
            w,
            child["id"],
            admission_date="2025-04-07",
            otp_registration_number="RB",
            entry_category_code="old_case",
            entry_subtype_code="returned_defaulter",
            previous_otp_admission_id=readmit["id"],
        ),
    )
    assert second.status_code == 201, second.text
    returned = await report(w, again["id"], expected=409)
    assert error_code(returned) == "OTP_EXIT_FOLLOW_UP_NOT_ALLOWED"
    for value in ("2025-04-07", "RB", second.json()["id"]):
        assert value not in returned.json()["error"]["message"]
    # So does a later SFP admission.
    await allow_sfp(w, permissions=SFP_CREATE_READ + ALL, code="sfp_and_otp")
    sfp_child, _, sfp_exit = await defaulted(w)
    sfp = await w.env.client.post(
        SFP,
        headers=w.worker_headers,
        json=admission_body(w, sfp_child["id"], admission_date="2025-04-01"),
    )
    assert sfp.status_code == 201, sfp.text
    assert error_code(await report(w, sfp_exit["id"], expected=409)) == (
        "OTP_EXIT_FOLLOW_UP_NOT_ALLOWED"
    )


async def test_death_report_correction_and_withdrawal(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission, record = await defaulted(w)
    created = (await report(w, record["id"], died_on="2025-03-28")).json()["death_report"]
    patch = report_url(record["id"])
    stale = await w.env.client.patch(
        patch,
        headers=w.worker_headers,
        json={"expected_updated_at": "2025-01-01T00:00:00+00:00", "died_on": "2025-03-27"},
    )
    assert stale.status_code == 409 and error_code(stale) == "OTP_EXIT_FOLLOW_UP_VERSION_CONFLICT"
    bad = await w.env.client.patch(
        patch,
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "died_on": "2025-04-05"},
    )
    assert bad.status_code == 400 and error_code(bad) == "OTP_EXIT_FOLLOW_UP_DATE_INVALID"
    fixed = await w.env.client.patch(
        patch,
        headers=w.worker_headers,
        json={
            "expected_updated_at": created["updated_at"],
            "died_on": "2025-03-27",
            "cause_of_death_as_recorded": "Malaria",
        },
    )
    assert fixed.status_code == 200, fixed.text
    corrected = await events(w, EventCode.OTP_EXIT_FOLLOW_UP_CORRECTED)
    assert len(corrected) == 1 and set(corrected[0].details) == REPORT_KEYS
    assert_safe(corrected[0].details)
    current = fixed.json()["death_report"]
    withdraw = report_url(record["id"], "/withdraw")
    early = await w.env.client.post(
        withdraw,
        headers=w.worker_headers,
        json={
            "expected_updated_at": current["updated_at"],
            "withdrawn_on": "2025-04-01",
            "withdrawal_reason_as_recorded": "Wrong child",
        },
    )
    assert early.status_code == 400 and error_code(early) == "OTP_EXIT_FOLLOW_UP_DATE_INVALID"
    withdrawn = await w.env.client.post(
        withdraw,
        headers=w.worker_headers,
        json={
            "expected_updated_at": current["updated_at"],
            "withdrawn_on": "2025-04-03",
            "withdrawal_reason_as_recorded": "Wrong child",
        },
    )
    assert withdrawn.status_code == 200, withdrawn.text
    body = withdrawn.json()
    assert body["death_report"] is None
    assert [item["withdrawal_reason_as_recorded"] for item in body["withdrawn_death_reports"]] == [
        "Wrong child"
    ]
    withdrawals = await events(w, EventCode.OTP_EXIT_FOLLOW_UP_WITHDRAWN)
    assert len(withdrawals) == 1 and set(withdrawals[0].details) == REPORT_KEYS
    assert_safe(withdrawals[0].details)
    # Nothing active to correct or withdraw now; a new report may be recorded.
    gone = await w.env.client.post(
        withdraw,
        headers=w.worker_headers,
        json={
            "expected_updated_at": current["updated_at"],
            "withdrawn_on": "2025-04-03",
            "withdrawal_reason_as_recorded": "Again",
        },
    )
    assert gone.status_code == 404 and error_code(gone) == "OTP_EXIT_FOLLOW_UP_NOT_FOUND"
    await report(w, record["id"])
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitFollowUpReport)) == 2
        stored = await db.get(OtpExitRecord, UUID(record["id"]))
        assert stored.exit_date == date(2025, 3, 24)


# Defaulter list ------------------------------------------------------------------------------


async def test_defaulter_list_filters_scope_and_facts(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    child, admission, unconfirmed = await defaulted(w)
    _, _, confirmed = await defaulted(w, confirmed_on="2025-03-26")
    _, recovered = await admitted(w)
    await record_exit(w, recovered["id"])
    visit = (await request(w, admission["id"], **{**RESULT, "child_status": "died"})).json()
    await report(w, unconfirmed["id"], otp_home_visit_id=visit["id"])
    returned = await w.env.client.post(
        OTP,
        headers=w.worker_headers,
        json=otp_body(
            w,
            child["id"],
            admission_date="2025-04-07",
            otp_registration_number="RET",
            entry_category_code="old_case",
            entry_subtype_code="returned_defaulter",
            previous_otp_admission_id=admission["id"],
        ),
    )

    async def page(headers=None, **params):
        response = await w.env.client.get(
            DEFAULTERS, headers=headers or w.worker_headers, params=params
        )
        assert response.status_code == 200, response.text
        return response.json()

    everything = await page()
    assert everything["total"] == 2
    ids = [item["otp_exit_record_id"] for item in everything["items"]]
    assert set(ids) == {unconfirmed["id"], confirmed["id"]}
    first = next(i for i in everything["items"] if i["otp_exit_record_id"] == unconfirmed["id"])
    assert first["death_reported"] is True and first["defaulter_confirmation"] == "unconfirmed"
    assert first["days_since_exit"] == (utc_now().date() - date(2025, 3, 24)).days
    assert first["latest_home_visit"]["id"] == visit["id"]
    assert first["home_visits_visible"] is True
    assert returned.status_code == 201, returned.text
    assert first["returned_admission_id"] == returned.json()["id"]
    assert "phone" not in str(everything) and "caregiver" not in str(everything)
    assert [i["otp_exit_record_id"] for i in (await page(confirmation="confirmed"))["items"]] == [
        confirmed["id"]
    ]
    assert (await page(confirmation="unconfirmed"))["total"] == 1
    assert (await page(death_reported="true"))["total"] == 1
    assert (await page(death_reported="false"))["total"] == 1
    assert (await page(exit_date_from="2025-03-25"))["total"] == 0
    assert (await page(service_location_id=w.nodes["bf"]["id"]))["total"] == 0
    invalid = await w.env.client.get(
        DEFAULTERS,
        headers=w.worker_headers,
        params={"exit_date_from": "2025-03-25", "exit_date_to": "2025-03-24"},
    )
    assert invalid.status_code == 422
    # Without otp.home_visits.read, no home visit is shown.
    exits_only = await account_factory("exits_only@example.com")
    await allow_otp(
        w, user=exits_only.id, permissions=["patients.read", "otp.exits.read"], code="eo"
    )
    plain = await page(headers=await login(w.env, exits_only.email))
    assert plain["total"] == 2
    for item in plain["items"]:
        assert item["home_visits_visible"] is False and item["latest_home_visit"] is None
        assert item["returned_admission_id"] is None
    remote = await account_factory("remote_def@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="remote_def")
    assert (await page(headers=await login(w.env, remote.email)))["total"] == 0
    nothing = await account_factory("nothing_def@example.com")
    await allow_otp(w, user=nothing.id, permissions=["patients.read"], code="nd")
    forbidden = await w.env.client.get(DEFAULTERS, headers=await login(w.env, nothing.email))
    assert forbidden.status_code == 403
    assert (await w.env.client.get(DEFAULTERS)).status_code == 401


async def test_confirmation_can_be_cleared_and_report_races_a_new_admission(world):
    import asyncio

    w = world
    await allow_otp(w, permissions=ALL)
    _, _, record = await defaulted(w, confirmed_on="2025-03-26")
    cleared = await w.env.client.patch(
        f"{EXITS}/{record['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": record["updated_at"], "defaulter_confirmed_on": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["defaulter_confirmation"] == "unconfirmed"
    await report(w, record["id"])

    child, admission, racing = await defaulted(w)
    readmission = otp_body(
        w,
        child["id"],
        admission_date="2025-04-07",
        otp_registration_number="RACE",
        entry_category_code="old_case",
        entry_subtype_code="returned_defaulter",
        previous_otp_admission_id=admission["id"],
    )
    reported, admitted_again = await asyncio.gather(
        w.env.client.post(
            report_url(racing["id"]), headers=w.worker_headers, json={"learned_on": "2025-04-02"}
        ),
        w.env.client.post(OTP, headers=w.worker_headers, json=readmission),
    )
    # A report never blocks the admission; a report after the admission is refused.
    assert admitted_again.status_code == 201, admitted_again.text
    assert reported.status_code in {201, 409}, reported.text
    if reported.status_code == 409:
        assert error_code(reported) == "OTP_EXIT_FOLLOW_UP_NOT_ALLOWED"
