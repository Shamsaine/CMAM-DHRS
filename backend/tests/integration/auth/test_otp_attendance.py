"""Stage 17 C-D: absences, attendance facts and the follow-up list (P21, P22)."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select
from test_locations import login
from test_otp_admissions import OTP, allow_otp, otp_body
from test_otp_exits import EXIT_ALL, admitted, error_code, events, new_child, record_exit
from test_transfers import act, send, sites

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.otp.models import OtpFollowUpVisit
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
FOLLOW_UP = "/api/v1/otp/follow-up-list"
HOME_VISIT_PERMISSIONS = [
    "otp.home_visits.read",
    "otp.home_visits.create",
    "otp.home_visits.correct",
]
ALL = EXIT_ALL + HOME_VISIT_PERMISSIONS + ["cmam.episodes.close"]
ITEM_KEYS = {
    "otp_admission_id",
    "patient_id",
    "child",
    "otp_registration_number",
    "service_location",
    "admission_date",
    "last_attended_on",
    "days_since_last_attended",
    "recorded_consecutive_absences",
    "last_recorded_absence_on",
    "community_health_worker_name",
    "home_visits_visible",
    "open_home_visit_id",
}


async def absence(w, admission_id, absence_date, *, expected=201, headers=None, **body):
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/absences",
        headers=headers or w.worker_headers,
        json={"absence_date": absence_date, **body},
    )
    assert response.status_code == expected, response.text
    return response


async def visit(w, admission_id, visit_date, outcome=None, *, headers=None):
    body = {"visit_date": visit_date}
    if outcome is not None:
        body["visit_outcome_code"] = outcome
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/visits", headers=headers or w.worker_headers, json=body
    )
    assert response.status_code == 201, response.text
    return response.json()


async def attendance(w, admission_id, *, headers=None):
    response = await w.env.client.get(
        f"{OTP}/{admission_id}/attendance", headers=headers or w.worker_headers
    )
    assert response.status_code == 200, response.text
    return response.json()


async def follow_up(w, *, headers=None, expected=200, **params):
    response = await w.env.client.get(FOLLOW_UP, headers=headers or w.worker_headers, params=params)
    assert response.status_code == expected, response.text
    return response.json()


# C. Absence and attendance -------------------------------------------------------------------


async def test_absence_is_an_ordinary_visit_with_outcome_absent(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    recorded = (await absence(w, admission["id"], "2025-03-10", visit_number=2)).json()
    assert set(recorded) == {"visit", "attendance"}
    stored = recorded["visit"]
    assert stored["visit_date"] == "2025-03-10" and stored["visit_number"] == 2
    assert stored["visit_outcome"]["code"] == "absent"
    assert stored["muac_mm"] is None and stored["weight_kg"] is None
    assert recorded["attendance"] == {
        "last_attended_on": "2025-03-03",
        "days_since_last_attended": (utc_now().date() - date(2025, 3, 3)).days,
        "recorded_consecutive_absences": 1,
        "last_recorded_absence_on": "2025-03-10",
        "enrollment_status": "active",
    }
    # The same visit appears in the ordinary visit list and is audited as a visit.
    visits = await w.env.client.get(f"{OTP}/{admission['id']}/visits", headers=w.worker_headers)
    assert [item["id"] for item in visits.json()["items"]] == [stored["id"]]
    created = await events(w, EventCode.OTP_VISIT_CREATED)
    assert len(created) == 1 and created[0].resource_id == UUID(stored["id"])
    # It is corrected through the ordinary visit PATCH.
    corrected = await w.env.client.patch(
        f"/api/v1/otp/visits/{stored['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": stored["updated_at"], "visit_outcome_code": "recovered"},
    )
    assert corrected.status_code == 200, corrected.text
    assert (await attendance(w, admission["id"]))["recorded_consecutive_absences"] == 0


async def test_absence_refused_on_a_date_with_a_visit_and_validated(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    await visit(w, admission["id"], "2025-03-10")
    taken = await absence(w, admission["id"], "2025-03-10", expected=409)
    assert error_code(taken) == "OTP_VISIT_DATE_TAKEN"
    await absence(w, admission["id"], "2025-03-17")
    again = await absence(w, admission["id"], "2025-03-17", expected=409)
    assert error_code(again) == "OTP_VISIT_DATE_TAKEN"
    tomorrow = (utc_now().date() + timedelta(days=1)).isoformat()
    for body, expected in (
        ({"absence_date": "2025-03-02"}, 400),
        ({"absence_date": tomorrow}, 400),
        ({"absence_date": None}, 422),
        ({"absence_date": "2025-03-24", "visit_outcome_code": "recovered"}, 422),
        ({"absence_date": "2025-03-24", "muac_mm": 110}, 422),
        ({"absence_date": "2025-03-24", "visit_number": 0}, 422),
    ):
        response = await w.env.client.post(
            f"{OTP}/{admission['id']}/absences", headers=w.worker_headers, json=body
        )
        assert response.status_code == expected, (body, response.text)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == 2
    # An ended enrollment refuses new absences, as for any visit.
    await record_exit(w, admission["id"], exit_date="2025-03-24")
    ended = await absence(w, admission["id"], "2025-03-24", expected=409)
    assert error_code(ended) == "OTP_VISIT_ENROLLMENT_ENDED"
    facts = await attendance(w, admission["id"])
    assert facts["enrollment_status"] == "ended" and facts["days_since_last_attended"] is None


async def test_attendance_facts_follow_the_documented_definitions(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    facts = await attendance(w, admission["id"])
    assert facts["otp_admission_id"] == admission["id"]
    assert facts["admission_date"] == "2025-03-03"
    assert facts["last_attended_on"] == "2025-03-03"
    assert facts["recorded_consecutive_absences"] == 0
    assert facts["last_recorded_absence_on"] is None
    await visit(w, admission["id"], "2025-03-10", "absent")
    await visit(w, admission["id"], "2025-03-17")  # no outcome counts as attended
    await visit(w, admission["id"], "2025-03-24", "absent")
    await visit(w, admission["id"], "2025-03-24", "absent")  # same date counts once
    await visit(w, admission["id"], "2025-03-31", "defaulter")
    facts = await attendance(w, admission["id"])
    assert facts["last_attended_on"] == "2025-03-17"
    assert facts["recorded_consecutive_absences"] == 2
    assert facts["last_recorded_absence_on"] == "2025-03-31"
    # An attended visit on the same date as an absence counts as attended.
    await visit(w, admission["id"], "2025-03-31", "recovered")
    facts = await attendance(w, admission["id"])
    assert facts["last_attended_on"] == "2025-03-31"
    assert facts["recorded_consecutive_absences"] == 0
    assert facts["last_recorded_absence_on"] == "2025-03-31"
    # A "died" visit outcome is not attendance.
    await visit(w, admission["id"], "2025-04-07", "died")
    assert (await attendance(w, admission["id"]))["last_attended_on"] == "2025-03-31"
    # Nothing was recorded or changed automatically: no exit, no lifecycle event.
    assert await events(w, EventCode.OTP_EXIT_RECORDED) == []
    assert await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED) == []


async def test_attendance_and_absence_scope(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    reader = await account_factory("reader17@example.com")
    await allow_otp(
        w, user=reader.id, permissions=["patients.read", "otp.visits.read"], code="vis_reader"
    )
    headers = await login(w.env, reader.email)
    assert (await attendance(w, admission["id"], headers=headers))["last_attended_on"]
    denied = await absence(w, admission["id"], "2025-03-10", expected=403, headers=headers)
    assert denied.status_code == 403
    remote = await account_factory("remote17@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="remote17")
    remote_headers = await login(w.env, remote.email)
    for method, path, body in (
        ("GET", f"{OTP}/{admission['id']}/attendance", None),
        ("POST", f"{OTP}/{admission['id']}/absences", {"absence_date": "2025-03-10"}),
    ):
        kwargs = {"json": body} if body else {}
        assert (await w.env.client.request(method, path, **kwargs)).status_code == 401
        hidden = await w.env.client.request(method, path, headers=remote_headers, **kwargs)
        assert hidden.status_code == 404, hidden.text
        missing = path.replace(admission["id"], str(uuid4()))
        unknown = await w.env.client.request(method, missing, headers=w.worker_headers, **kwargs)
        assert unknown.status_code == 404


# D. Follow-up list ---------------------------------------------------------------------------


async def test_follow_up_list_contains_only_active_care_and_orders_by_attendance(world):
    w = await sites(
        world, origin=ALL + ["transfers.create", "transfers.read", "transfers.record_outcome"]
    )
    _, recent = await admitted(w, admission_date="2025-03-17")
    _, older = await admitted(w, admission_date="2025-03-03")
    _, same_day = await admitted(w, admission_date="2025-03-03")
    _, exited = await admitted(w)
    await record_exit(w, exited["id"], exit_date="2025-03-10")
    _, transferred = await admitted(w)
    slip = (await send(w, transferred["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
    await absence(w, older["id"], "2025-03-10")
    await absence(w, older["id"], "2025-03-17")
    page = await follow_up(w)
    ids = [item["otp_admission_id"] for item in page["items"]]
    assert page["total"] == 3
    # Oldest last attendance first; ties by admission id (stable).
    tied = sorted([older["id"], same_day["id"]])
    assert ids == [*tied, recent["id"]]
    for item in page["items"]:
        assert set(item) == ITEM_KEYS
        assert "phone_number" not in str(item) and "caregiver" not in str(item)
    first = next(item for item in page["items"] if item["otp_admission_id"] == older["id"])
    assert first["recorded_consecutive_absences"] == 2
    assert first["last_recorded_absence_on"] == "2025-03-17"
    assert first["last_attended_on"] == "2025-03-03"
    assert first["days_since_last_attended"] == (utc_now().date() - date(2025, 3, 3)).days
    assert first["community_health_worker_name"] == "CHW Halima"
    assert first["home_visits_visible"] is True and first["open_home_visit_id"] is None


async def test_follow_up_filters_are_chosen_by_the_caller(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, none = await admitted(w)
    _, one = await admitted(w)
    _, three = await admitted(w)
    await absence(w, one["id"], "2025-03-10")
    for day in ("2025-03-10", "2025-03-17", "2025-03-24"):
        await absence(w, three["id"], day)
    await visit(w, none["id"], "2025-03-20")

    def ids(page):
        return {item["otp_admission_id"] for item in page["items"]}

    assert ids(await follow_up(w, min_recorded_consecutive_absences=0)) == {
        none["id"],
        one["id"],
        three["id"],
    }
    assert ids(await follow_up(w, min_recorded_consecutive_absences=1)) == {one["id"], three["id"]}
    assert ids(await follow_up(w, min_recorded_consecutive_absences=3)) == {three["id"]}
    assert ids(await follow_up(w, min_recorded_consecutive_absences=4)) == set()
    assert ids(await follow_up(w, last_attended_before="2025-03-20")) == {one["id"], three["id"]}
    assert ids(await follow_up(w, last_attended_before="2025-03-03")) == set()
    assert ids(await follow_up(w, service_location_id=w.nodes["bf"]["id"])) == set()
    requested = await w.env.client.post(
        f"{OTP}/{three['id']}/home-visits",
        headers=w.worker_headers,
        json={"requested_on": "2025-03-25", "reason_codes": ["absenteeism"]},
    )
    assert requested.status_code == 201, requested.text
    open_page = await follow_up(w, has_open_home_visit=True)
    assert ids(open_page) == {three["id"]}
    assert open_page["items"][0]["open_home_visit_id"] == requested.json()["id"]
    assert ids(await follow_up(w, has_open_home_visit=False)) == {none["id"], one["id"]}
    for params in (
        {"min_recorded_consecutive_absences": -1},
        {"min_recorded_consecutive_absences": "two"},
        {"last_attended_before": "soon"},
        {"page_size": 101},
    ):
        response = await w.env.client.get(FOLLOW_UP, headers=w.worker_headers, params=params)
        assert response.status_code == 422, params
    # No default threshold exists: without filters everyone in care is listed.
    assert (await follow_up(w))["total"] == 3


async def test_follow_up_scope_and_home_visit_visibility(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    requested = await w.env.client.post(
        f"{OTP}/{admission['id']}/home-visits",
        headers=w.worker_headers,
        json={"requested_on": "2025-03-25", "reason_codes": ["absenteeism"]},
    )
    assert requested.status_code == 201
    visits_only = await account_factory("visits_only@example.com")
    await allow_otp(
        w, user=visits_only.id, permissions=["patients.read", "otp.visits.read"], code="vo"
    )
    headers = await login(w.env, visits_only.email)
    page = await follow_up(w, headers=headers)
    assert page["total"] == 1
    assert page["items"][0]["home_visits_visible"] is False
    assert page["items"][0]["open_home_visit_id"] is None
    # Filtering on home visits needs otp.home_visits.read somewhere.
    denied = await w.env.client.get(
        FOLLOW_UP, headers=headers, params={"has_open_home_visit": "true"}
    )
    assert denied.status_code == 403
    remote = await account_factory("remote_fu@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="remote_fu")
    assert (await follow_up(w, headers=await login(w.env, remote.email)))["total"] == 0
    nothing = await account_factory("nothing_fu@example.com")
    await allow_otp(
        w, user=nothing.id, permissions=["patients.read", "otp.admissions.read"], code="nf"
    )
    forbidden = await w.env.client.get(FOLLOW_UP, headers=await login(w.env, nothing.email))
    assert forbidden.status_code == 403
    assert (await w.env.client.get(FOLLOW_UP)).status_code == 401
    # GET routes write no audit event.
    before = len(await events(w, EventCode.OTP_HOME_VISIT_RECORDED))
    await follow_up(w)
    assert len(await events(w, EventCode.OTP_HOME_VISIT_RECORDED)) == before


async def test_follow_up_list_of_50_uses_a_constant_number_of_queries(world):
    w = world
    await allow_otp(w, permissions=ALL)
    for index in range(50):
        child = await new_child(w)
        created = await w.env.client.post(
            OTP,
            headers=w.worker_headers,
            json=otp_body(w, child["id"], otp_registration_number=f"FU-{index}"),
        )
        assert created.status_code == 201
        if index % 2:
            await absence(w, created.json()["id"], "2025-03-10")
    statements = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = w.env.database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        small = await follow_up(w, page_size=5)
        small_count = len(statements)
        statements.clear()
        large = await follow_up(w, page_size=50)
        large_count = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert small["total"] == large["total"] == 50 and len(large["items"]) == 50
    assert large_count == small_count, (small_count, large_count)
    print(f"follow-up list queries for 50 rows: {large_count}")
    assert large_count <= 12


async def test_concurrent_absences_on_one_date_write_one_row(world):
    import asyncio

    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    responses = await asyncio.gather(
        *(
            w.env.client.post(
                f"{OTP}/{admission['id']}/absences",
                headers=w.worker_headers,
                json={"absence_date": "2025-03-10"},
            )
            for _ in range(2)
        )
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpFollowUpVisit)) == 1


async def test_three_or_more_absences_change_nothing(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    for day in ("2025-03-10", "2025-03-17", "2025-03-24", "2025-03-31"):
        await absence(w, admission["id"], day)
    facts = await attendance(w, admission["id"])
    assert facts["recorded_consecutive_absences"] == 4 and facts["enrollment_status"] == "active"
    assert await events(w, EventCode.OTP_EXIT_RECORDED) == []
    assert await events(w, EventCode.OTP_HOME_VISIT_RECORDED) == []
    assert await events(w, EventCode.CMAM_EPISODE_CLOSED) == []
    detail = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.worker_headers)).json()
    assert detail["exit"] is None and detail["component_enrollment"]["status"] == "active"


async def test_transfer_cancel_and_receipt_in_the_follow_up_list(world):
    origin = ALL + ["transfers.create", "transfers.read", "transfers.record_outcome"]
    w = await sites(world, origin=origin)
    _, admission = await admitted(w)
    await absence(w, admission["id"], "2025-03-10")
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    assert (await follow_up(w))["total"] == 0
    await act(
        w,
        slip["id"],
        "cancel",
        {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "Stayed"},
    )
    back = await follow_up(w)
    assert [item["otp_admission_id"] for item in back["items"]] == [admission["id"]]
    assert back["items"][0]["recorded_consecutive_absences"] == 1
    # An OTP -> OTP transfer received at bf: only the new site lists the child, counting anew.
    to_otp = (await send(w, admission["id"], transfer_date="2025-03-24")).json()
    received = await w.env.client.post(
        f"/api/v1/transfers/{to_otp['id']}/otp-admission",
        headers=w.dest_headers,
        json={"admission_date": "2025-03-25"},
    )
    assert received.status_code == 201, received.text
    assert (await follow_up(w))["total"] == 0
    there = await follow_up(w, headers=w.dest_headers)
    assert [item["otp_admission_id"] for item in there["items"]] == [
        received.json()["admission"]["id"]
    ]
    assert there["items"][0]["recorded_consecutive_absences"] == 0
    assert there["items"][0]["last_attended_on"] == "2025-03-25"


async def test_follow_up_list_paginates_after_scoping(world):
    w = world
    await allow_otp(w, permissions=ALL)
    created = [(await admitted(w))[1]["id"] for _ in range(3)]
    first = await follow_up(w, page_size=2)
    second = await follow_up(w, page_size=2, page=2)
    assert first["total"] == second["total"] == 3
    listed = [item["otp_admission_id"] for item in first["items"] + second["items"]]
    assert sorted(listed) == sorted(created) and len(set(listed)) == 3
