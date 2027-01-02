"""Stage 16: transfer outcomes (E), correction, closure and history (F), and authorization,
audit atomicity and guidance (G)."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session
from test_locations import login
from test_otp_admissions import OTP, allow_otp, otp_body
from test_otp_exits import EPISODES, EXITS, admitted, error_code, events, new_child
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp
from test_transfers import (
    TRANSFER_PERMISSIONS,
    TRANSFERS,
    act,
    assert_safe,
    receive,
    refuse,
    return_to_otp,
    send,
    sent_to_sc,
    sites,
    state,
    third_site,
    transfer_body,
    transfer_row,
)

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ComponentTransfer
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpExitRecord
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
GUIDANCE = "/api/v1/otp/guidance"
TRANSFER_KEYS = [
    "otp.refer_sc.criteria",
    "otp.refer_sc.no_progress_weeks",
    "otp.missing_patient.transfer_days",
]
TRANSFER_EVENTS = [
    EventCode.CMAM_TRANSFER_RECORDED.value,
    EventCode.CMAM_TRANSFER_OUTCOME_RECORDED.value,
    EventCode.CMAM_TRANSFER_CORRECTED.value,
    EventCode.CMAM_TRANSFER_SLIP_VIEWED.value,
    EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED.value,
]


async def exit_of(w, admission_id):
    async with w.env.database.session_factory() as db, db.begin():
        return await db.scalar(
            select(OtpExitRecord).where(OtpExitRecord.otp_admission_id == UUID(admission_id))
        )


# E. Outcomes --------------------------------------------------------------------------------


async def test_arrival_at_sc_by_destination_or_origin_and_not_for_registered_otp(world):
    w = await sites(world)
    _, admission = await admitted(w)
    to_sc = (await send(w, admission["id"], to="inpatient_care")).json()
    early = await act(
        w,
        to_sc["id"],
        "arrival",
        {"arrived_on": "2025-03-19"},
        headers=w.dest_headers,
        expected=400,
    )
    assert error_code(early) == "TRANSFER_DATE_INVALID"
    future = (utc_now().date() + timedelta(days=1)).isoformat()
    late = await act(
        w, to_sc["id"], "arrival", {"arrived_on": future}, headers=w.dest_headers, expected=400
    )
    assert error_code(late) == "TRANSFER_DATE_INVALID"
    arrived = (
        await act(w, to_sc["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    ).json()
    assert arrived["status"] == "arrived" and arrived["outcome_date"] == "2025-03-21"
    assert arrived["days_since_transfer"] is None
    after = await state(w, admission)
    assert after.closed_on is None and after.ended_on == date(2025, 3, 20)
    async with w.env.database.session_factory() as db, db.begin():
        enrollments = await db.scalar(
            select(func.count())
            .select_from(ComponentEnrollment)
            .where(ComponentEnrollment.episode_id == UUID(admission["episode"]["id"]))
        )
    assert enrollments == 1  # no SC enrollment is created
    # Origin confirms an arrival (phone call or returned slip).
    _, second = await admitted(w)
    by_origin = (await send(w, second["id"], to="inpatient_care")).json()
    confirmed = await act(w, by_origin["id"], "arrival", {"arrived_on": "2025-03-22"})
    assert confirmed.json()["status"] == "arrived"
    assert (await transfer_row(w, by_origin["id"])).outcome_recorded_by_user_id == w.worker.id
    # A registered OTP destination receives by admission, not by arrival.
    _, third = await admitted(w)
    otp = (await send(w, third["id"])).json()
    for headers in (w.dest_headers, w.worker_headers):
        refused = await act(
            w, otp["id"], "arrival", {"arrived_on": "2025-03-22"}, headers=headers, expected=409
        )
        assert error_code(refused) == "TRANSFER_RECEIVE_BY_ADMISSION"
    # An OTP not in the system: arrival is confirmed by the origin.
    _, fourth = await admitted(w)
    unregistered = (
        await send(w, fourth["id"], dest=None, destination_name_as_recorded="Unregistered Clinic")
    ).json()
    await act(w, unregistered["id"], "arrival", {"arrived_on": "2025-03-23"})
    events_ = await events(w, EventCode.CMAM_TRANSFER_OUTCOME_RECORDED)
    assert len(events_) == 3
    for row in events_:
        assert_safe(row.details)


async def test_not_arrived_changes_nothing_else_and_days_is_a_plain_number(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    before = await state(w, admission)
    marked = (await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-28"})).json()
    assert marked["status"] == "not_arrived" and marked["outcome_date"] == "2025-03-28"
    assert isinstance(marked["days_since_transfer"], int)
    assert marked["days_since_transfer"] == (utc_now().date() - date(2025, 3, 20)).days
    # No 7-day comparison exists anywhere in the response.
    assert "7" not in str(marked["hints"]) and marked["hints"] == []
    after = await state(w, admission)
    assert (after.ended_on, after.closed_on, after.exits) == (
        before.ended_on,
        before.closed_on,
        before.exits,
    )
    again = await act(w, slip["id"], "not-arrived", {}, expected=409)
    assert error_code(again) == "TRANSFER_STATUS_INVALID"
    # The destination may also record it; without a date the outcome date stays empty.
    _, second = await admitted(w)
    slip2 = (await send(w, second["id"])).json()
    by_destination = (await act(w, slip2["id"], "not-arrived", {}, headers=w.dest_headers)).json()
    assert by_destination["outcome_date"] is None
    # Nothing marks a child missing automatically: an old pending transfer stays pending.
    _, third = await admitted(w)
    old = (await send(w, third["id"], transfer_date="2025-03-04")).json()
    listing = (
        await w.env.client.get(TRANSFERS, headers=w.worker_headers, params={"status": "pending"})
    ).json()
    assert old["id"] in [item["id"] for item in listing["items"]]


async def test_death_in_transit_from_otp_creates_died_exit_and_closes_episode(world):
    w = await sites(world)
    child, admission = await admitted(w)
    async with w.env.database.session_factory() as db, db.begin():
        patient_before = (await db.get(Patient, UUID(child["id"]))).updated_at
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    for body, code in (
        ({"died_on": "2025-03-19"}, "TRANSFER_DATE_INVALID"),
        ({"died_on": (utc_now().date() + timedelta(days=1)).isoformat()}, "TRANSFER_DATE_INVALID"),
    ):
        response = await act(w, slip["id"], "death-in-transit", body, expected=400)
        assert error_code(response) == code
    # The destination cannot record a death in transit (origin only).
    hidden = await act(
        w,
        slip["id"],
        "death-in-transit",
        {"died_on": "2025-03-21"},
        headers=w.dest_headers,
        expected=404,
    )
    assert hidden.status_code == 404
    died = (
        await act(
            w,
            slip["id"],
            "death-in-transit",
            {"died_on": "2025-03-21", "cause_of_death_as_recorded": "Severe vomiting"},
        )
    ).json()
    assert died["status"] == "died_in_transit" and died["outcome_date"] == "2025-03-21"
    record = await exit_of(w, admission["id"])
    assert record.exit_date == date(2025, 3, 21) and record.episode_closed_by_exit is True
    assert record.cause_of_death_as_recorded == "Severe vomiting"
    after = await state(w, admission)
    assert after.ended_on == after.closed_on == date(2025, 3, 21)
    exit_detail = (
        await w.env.client.get(f"{OTP}/{admission['id']}/exit", headers=w.worker_headers)
    ).json()
    assert exit_detail["exit_category"]["code"] == "died"
    recorded = await events(w, EventCode.OTP_EXIT_RECORDED)
    assert len(recorded) == 1
    assert len(await events(w, EventCode.CMAM_EPISODE_CLOSED)) == 1
    # The exit created this way is corrected only through the transfer; the cause may change.
    for change in ({"exit_date": "2025-03-22"}, {"exit_category_code": "recovered"}):
        managed = await w.env.client.patch(
            f"{EXITS}/{record.id}",
            headers=w.worker_headers,
            json={"expected_updated_at": exit_detail["updated_at"], **change},
        )
        assert managed.status_code == 409 and error_code(managed) == "OTP_EXIT_MANAGED_BY_TRANSFER"
    cause = await w.env.client.patch(
        f"{EXITS}/{record.id}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": exit_detail["updated_at"],
            "cause_of_death_as_recorded": "Dehydration",
        },
    )
    assert cause.status_code == 200, cause.text
    # The Patient record does not change.
    assert await events(w, EventCode.PATIENT_UPDATED) == []
    async with w.env.database.session_factory() as db, db.begin():
        stored = await db.get(Patient, UUID(child["id"]))
        assert stored.updated_at == patient_before


async def test_death_in_transit_keeps_episode_open_with_active_sfp(world):
    w = await sites(world)
    await allow_sfp(w, permissions=SFP_CREATE_READ, code="sfp_staff")
    child = await new_child(w)
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    otp = (
        await w.env.client.post(OTP, headers=w.worker_headers, json=otp_body(w, child["id"]))
    ).json()
    slip = (await send(w, otp["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-21"})
    record = await exit_of(w, otp["id"])
    assert record.episode_closed_by_exit is False
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(sfp.json()["episode"]["id"]))
        assert episode.closed_on is None


async def test_death_in_transit_from_sc_creates_no_otp_exit(world):
    w = await sites(world)
    _, admission, to_sc = await sent_to_sc(w)
    back = (await return_to_otp(w, to_sc["id"])).json()
    refused = await act(
        w,
        back["id"],
        "death-in-transit",
        {"died_on": "2025-04-02", "cause_of_death_as_recorded": "Unknown"},
        headers=w.dest_headers,
        expected=400,
    )
    assert error_code(refused) == "TRANSFER_FIELD_NOT_ALLOWED"
    died = (
        await act(
            w, back["id"], "death-in-transit", {"died_on": "2025-04-02"}, headers=w.dest_headers
        )
    ).json()
    assert died["status"] == "died_in_transit"
    assert await exit_of(w, admission["id"]) is None
    after = await state(w, admission)
    assert after.closed_on == date(2025, 4, 2)
    row = await transfer_row(w, back["id"])
    assert row.episode_closed_by_outcome is True
    # Correcting the date moves the Episode close date it caused.
    corrected = await w.env.client.patch(
        f"{TRANSFERS}/{back['id']}",
        headers=w.dest_headers,
        json={"expected_updated_at": died["updated_at"], "died_on": "2025-04-03"},
    )
    assert corrected.status_code == 200, corrected.text
    assert (await state(w, admission)).closed_on == date(2025, 4, 3)


async def test_cancel_restores_same_enrollment_and_its_refusals(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    cancelled = (
        await act(
            w,
            slip["id"],
            "cancel",
            {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "Stayed home"},
        )
    ).json()
    assert cancelled["status"] == "cancelled"
    after = await state(w, admission)
    assert after.ended_on is None and after.ended_by is None
    reinstated = await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED)
    assert len(reinstated) == 1
    assert reinstated[0].details == {
        "component_code": "outpatient_care",
        "episode_id": admission["episode"]["id"],
    }
    assert str(reinstated[0].resource_id) == admission["component_enrollment"]["id"]
    # The same admission continues: new visits work again.
    visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-24"},
    )
    assert visit.status_code == 201, visit.text
    again = await act(
        w,
        slip["id"],
        "cancel",
        {"cancelled_on": "2025-03-22", "cancellation_reason_as_recorded": "Again"},
        expected=409,
    )
    assert error_code(again) == "TRANSFER_STATUS_INVALID"
    blank = await act(w, slip["id"], "cancel", {"cancelled_on": "2025-03-22"}, expected=422)
    assert blank.status_code == 422

    # Refused when arrived.
    _, second = await admitted(w)
    to_sc = (await send(w, second["id"], to="inpatient_care")).json()
    await act(w, to_sc["id"], "arrival", {"arrived_on": "2025-03-21"})
    arrived = await act(
        w,
        to_sc["id"],
        "cancel",
        {"cancelled_on": "2025-03-22", "cancellation_reason_as_recorded": "Late"},
        expected=409,
    )
    assert error_code(arrived) == "TRANSFER_STATUS_INVALID"

    # Refused when the Episode is closed (staff closed it after "not arrived").
    _, third = await admitted(w)
    slip3 = (await send(w, third["id"])).json()
    await act(w, slip3["id"], "not-arrived", {})
    await w.env.client.post(
        f"{EPISODES}/{third['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-03-25"},
    )
    closed = await act(
        w,
        slip3["id"],
        "cancel",
        {"cancelled_on": "2025-03-26", "cancellation_reason_as_recorded": "Found"},
        expected=409,
    )
    assert error_code(closed) == "CMAM_EPISODE_CLOSED"
    assert (await state(w, third)).ended_on == date(2025, 3, 20)

    # Refused when another outpatient enrollment is active (the child was received elsewhere
    # through a later transfer is impossible while this one is unresolved, so set it up raw).
    _, fourth = await admitted(w)
    slip4 = (await send(w, fourth["id"])).json()
    async with w.env.database.session_factory() as db, db.begin():
        source = await db.get(ComponentEnrollment, UUID(fourth["component_enrollment"]["id"]))
        db.add(
            ComponentEnrollment(
                episode_id=source.episode_id,
                component_id=source.component_id,
                service_location_id=UUID(w.nodes["bf"]["id"]),
                enrolled_on=date(2025, 3, 22),
                enrolled_by_user_id=w.worker.id,
            )
        )
    active = await act(
        w,
        slip4["id"],
        "cancel",
        {"cancelled_on": "2025-03-23", "cancellation_reason_as_recorded": "Found"},
        expected=409,
    )
    assert error_code(active) == "CMAM_ACTIVE_ENROLLMENT_EXISTS"


async def test_cancel_return_from_sc_changes_no_enrollment(world):
    w = await sites(world)
    _, admission, to_sc = await sent_to_sc(w)
    back = (await return_to_otp(w, to_sc["id"])).json()
    await act(
        w,
        back["id"],
        "cancel",
        {"cancelled_on": "2025-04-02", "cancellation_reason_as_recorded": "Stays at SC"},
        headers=w.dest_headers,
    )
    assert (await state(w, admission)).ended_on == date(2025, 3, 20)
    assert await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED) == []
    # The child is again at the SC under the parent; a new return may be recorded.
    await return_to_otp(w, to_sc["id"], transfer_date="2025-04-05")


async def test_every_status_transition_outside_the_table_is_refused(world):
    w = await sites(world)
    actions = {
        "arrival": {"arrived_on": "2025-03-25"},
        "not-arrived": {},
        "death-in-transit": {"died_on": "2025-03-25"},
        "cancel": {"cancelled_on": "2025-03-25", "cancellation_reason_as_recorded": "x"},
    }
    allowed = {
        "pending": {"arrival", "not-arrived", "death-in-transit", "cancel"},
        "not_arrived": {"arrival", "death-in-transit", "cancel"},
    }

    async def in_status(status):
        _, admission = await admitted(w)
        if status == "refused":
            return (await refuse(w, admission["id"])).json()
        slip = (await send(w, admission["id"], to="inpatient_care")).json()
        if status == "not_arrived":
            await act(w, slip["id"], "not-arrived", {})
        elif status in {"arrived", "died_in_transit", "cancelled"}:
            action = {
                "arrived": "arrival",
                "died_in_transit": "death-in-transit",
                "cancelled": "cancel",
            }[status]
            await act(w, slip["id"], action, actions[action])
        return slip

    for status in ("not_arrived", "arrived", "died_in_transit", "cancelled", "refused"):
        slip = await in_status(status)
        for action, body in actions.items():
            if action in allowed.get(status, set()):
                continue
            response = await act(w, slip["id"], action, body, expected=None)
            assert response.status_code == 409, (status, action, response.text)
            assert error_code(response) in {"TRANSFER_STATUS_INVALID", "TRANSFER_EPISODE_CLOSED"}
        assert (await transfer_row(w, slip["id"])).status == status


# F. Correction, closure, history ------------------------------------------------------------


async def test_transfer_date_correction_moves_enrollment_end_and_respects_bounds(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-12"},
    )
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    url = f"{TRANSFERS}/{slip['id']}"

    async def patch(body, expected=200, version=None):
        response = await w.env.client.patch(
            url,
            headers=w.worker_headers,
            json={"expected_updated_at": version or current["updated_at"], **body},
        )
        assert response.status_code == expected, response.text
        return response

    current = slip
    current = (await patch({"transfer_date": "2025-03-15"})).json()
    assert (await state(w, admission)).ended_on == date(2025, 3, 15)
    corrected = await events(w, EventCode.CMAM_TRANSFER_CORRECTED, slip["id"])
    assert corrected[-1].details["changed_fields"] == ["transfer_date"]
    assert_safe(corrected[-1].details)
    assert len(await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED)) == 1
    for body, code in (
        ({"transfer_date": "2025-03-11"}, "TRANSFER_DATE_INVALID"),
        ({"transfer_date": "2025-03-01"}, "TRANSFER_DATE_INVALID"),
        (
            {"transfer_date": (utc_now().date() + timedelta(days=1)).isoformat()},
            "TRANSFER_DATE_INVALID",
        ),
        ({"reason_codes": []}, "TRANSFER_REASON_INVALID"),
        ({"reason_codes": ["other"]}, "TRANSFER_REASON_INVALID"),
        ({"outcome_date": "2025-03-20"}, "TRANSFER_FIELD_NOT_ALLOWED"),
        ({"died_on": "2025-03-20"}, "TRANSFER_FIELD_NOT_ALLOWED"),
        ({"refusal_reason_as_recorded": "x"}, "TRANSFER_FIELD_NOT_ALLOWED"),
        ({"cancellation_reason_as_recorded": "x"}, "TRANSFER_FIELD_NOT_ALLOWED"),
    ):
        response = await patch(body, expected=400)
        assert error_code(response) == code, body
    for body in (
        {"status": "arrived"},
        {"episode_id": str(uuid4())},
        {"to_component_code": "outpatient_care"},
        {},
    ):
        await patch(body, expected=422)
    stale = await patch({"comments_as_recorded": "x"}, expected=409, version=slip["updated_at"])
    assert error_code(stale) == "TRANSFER_VERSION_CONFLICT"
    current = (
        await patch({"reason_codes": ["oedema", "other"], "other_reason_as_recorded": "Fever"})
    ).json()
    assert [r["code"] for r in current["reasons"]] == ["oedema", "other"]

    # Arrival at the SC: the arrival date is correctable but may not pass the return to OTP.
    current = (
        await act(w, slip["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    ).json()
    current = (await patch({"outcome_date": "2025-03-22"})).json()
    back = (await return_to_otp(w, slip["id"], transfer_date="2025-03-25")).json()
    beyond = await patch({"outcome_date": "2025-03-26"}, expected=400)
    assert error_code(beyond) == "TRANSFER_DATE_INVALID"
    early_return = await w.env.client.patch(
        f"{TRANSFERS}/{back['id']}",
        headers=w.dest_headers,
        json={"expected_updated_at": back["updated_at"], "transfer_date": "2025-03-21"},
    )
    assert early_return.status_code == 400
    # The transfer date may not pass the outcome date either.
    passed = await patch({"transfer_date": "2025-03-23"}, expected=400)
    assert error_code(passed) == "TRANSFER_DATE_INVALID"
    # A resolved transfer's destination cannot be changed.
    resolved = await patch({"destination_name_as_recorded": "Elsewhere"}, expected=400)
    assert error_code(resolved) == "TRANSFER_FIELD_NOT_ALLOWED"


async def test_died_on_correction_moves_exit_enrollment_and_episode(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    died = (await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-22"})).json()
    corrected = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": died["updated_at"], "died_on": "2025-03-24"},
    )
    assert corrected.status_code == 200, corrected.text
    record = await exit_of(w, admission["id"])
    after = await state(w, admission)
    assert record.exit_date == after.ended_on == after.closed_on == date(2025, 3, 24)
    # A transfer-date correction no longer moves the enrollment end (it follows the death).
    moved = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": corrected.json()["updated_at"], "transfer_date": "2025-03-21"},
    )
    assert moved.status_code == 200, moved.text
    assert (await state(w, admission)).ended_on == date(2025, 3, 24)


async def test_received_arrival_date_is_not_corrected_here_and_redirect_hides_old_slip(
    world, account_factory
):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    received = (await receive(w, slip["id"])).json()
    response = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": received["transfer"]["updated_at"],
            "outcome_date": "2025-03-26",
        },
    )
    assert response.status_code == 400 and error_code(response) == "TRANSFER_FIELD_NOT_ALLOWED"

    # The child turned up at a different OTP: the origin redirects, the new site receives.
    third = await third_site(w, account_factory)
    _, second = await admitted(w)
    slip2 = (await send(w, second["id"])).json()
    redirect = await w.env.client.patch(
        f"{TRANSFERS}/{slip2['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": slip2["updated_at"],
            "destination_location_id": w.nodes["afl"]["id"],
        },
    )
    assert redirect.status_code == 200, redirect.text
    assert redirect.json()["destination"]["location_id"] == w.nodes["afl"]["id"]
    assert (
        await w.env.client.get(f"{TRANSFERS}/{slip2['id']}", headers=w.dest_headers)
    ).status_code == 404
    assert (await w.env.client.get(f"{TRANSFERS}/{slip2['id']}", headers=third)).status_code == 200
    assert (await receive(w, slip2["id"], expected=404)).status_code == 404
    await receive(w, slip2["id"], headers=third)
    # Redirecting an OTP -> OTP transfer back to the origin is refused.
    _, fourth = await admitted(w)
    slip4 = (await send(w, fourth["id"])).json()
    same = await w.env.client.patch(
        f"{TRANSFERS}/{slip4['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": slip4["updated_at"],
            "destination_location_id": w.nodes["af"]["id"],
        },
    )
    assert same.status_code == 400 and error_code(same) == "TRANSFER_DESTINATION_INVALID"
    # The destination cannot correct; corrections belong to the origin.
    denied = await w.env.client.patch(
        f"{TRANSFERS}/{slip4['id']}",
        headers=w.dest_headers,
        json={"expected_updated_at": slip4["updated_at"], "comments_as_recorded": "x"},
    )
    assert denied.status_code == 404


async def test_manual_close_blocked_while_pending_allowed_after_not_arrived_or_sc_arrival(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    close = f"{EPISODES}/{admission['episode']['id']}/close"
    pending = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-03-25"}
    )
    assert pending.status_code == 409 and error_code(pending) == "CMAM_TRANSFER_PENDING"
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
    early = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-03-26"}
    )
    assert early.status_code == 400 and error_code(early) == "CMAM_EPISODE_DATE_INVALID"
    closed = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-03-27"}
    )
    assert closed.status_code == 200, closed.text

    _, second = await admitted(w)
    to_sc = (await send(w, second["id"], to="inpatient_care")).json()
    await act(w, to_sc["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    after_sc = await w.env.client.post(
        f"{EPISODES}/{second['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-03-21"},
    )
    assert after_sc.status_code == 200, after_sc.text
    # A return to OTP is then refused: the Episode is closed.
    closed_return = await return_to_otp(w, to_sc["id"], expected=409)
    assert error_code(closed_return) == "TRANSFER_EPISODE_CLOSED"


# G. Authorization, audit atomicity, guidance ------------------------------------------------


async def test_401_403_404_on_every_new_route(world, account_factory):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    routes = [
        ("POST", f"{OTP}/{admission['id']}/transfers", transfer_body(w)),
        (
            "POST",
            f"{OTP}/{admission['id']}/transfer-refusals",
            {"transfer_date": "2025-03-20", "reason_codes": ["anorexia"]},
        ),
        ("GET", TRANSFERS, None),
        ("GET", f"{TRANSFERS}/{slip['id']}", None),
        (
            "PATCH",
            f"{TRANSFERS}/{slip['id']}",
            {"expected_updated_at": slip["updated_at"], "comments_as_recorded": "x"},
        ),
        (
            "POST",
            f"{TRANSFERS}/{slip['id']}/return-to-otp",
            {
                "transfer_date": "2025-04-01",
                "reason_codes": ["good_appetite"],
                "destination_location_id": w.nodes["af"]["id"],
            },
        ),
        ("POST", f"{TRANSFERS}/{slip['id']}/otp-admission", {"admission_date": "2025-03-25"}),
        ("POST", f"{TRANSFERS}/{slip['id']}/arrival", {"arrived_on": "2025-03-21"}),
        ("POST", f"{TRANSFERS}/{slip['id']}/not-arrived", {}),
        ("POST", f"{TRANSFERS}/{slip['id']}/death-in-transit", {"died_on": "2025-03-21"}),
        (
            "POST",
            f"{TRANSFERS}/{slip['id']}/cancel",
            {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "x"},
        ),
        ("GET", f"{GUIDANCE}/transfer", None),
    ]
    # No transfers.* anywhere (but OTP access at the origin site): 403 on transfer routes.
    plain = await third_site(
        w,
        account_factory,
        node="af",
        permissions=["patients.read", "otp.admissions.read"],
        code="plain",
    )
    # Every transfers.* permission, but at a third site: 404 (existence is not revealed).
    remote = await third_site(
        w,
        account_factory,
        node="afl",
        permissions=TRANSFER_PERMISSIONS
        + ["otp.admissions.create", "otp.exits.create", "otp.admissions.read", "patients.read"],
        code="remote",
    )
    for method, path, body in routes:
        kwargs = {"json": body} if body is not None else {}
        anonymous = await w.env.client.request(method, path, **kwargs)
        assert anonymous.status_code == 401, (method, path)
        forbidden = await w.env.client.request(method, path, headers=plain, **kwargs)
        assert forbidden.status_code == 403, (method, path, forbidden.text)
        if path.endswith("/transfer") or path == TRANSFERS:
            continue
        hidden = await w.env.client.request(method, path, headers=remote, **kwargs)
        assert hidden.status_code == 404, (method, path, hidden.text)
        missing = path.replace(slip["id"], str(uuid4())).replace(admission["id"], str(uuid4()))
        unknown = await w.env.client.request(method, missing, headers=w.worker_headers, **kwargs)
        assert unknown.status_code == 404, (method, missing, unknown.text)
    assert (await w.env.client.get(TRANSFERS, headers=remote)).json()["total"] == 0
    assert (await transfer_row(w, slip["id"])).status == "pending"
    # 404 bodies are identical for hidden and absent transfers.
    hidden = await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=remote)
    absent = await w.env.client.get(f"{TRANSFERS}/{uuid4()}", headers=remote)
    assert hidden.json()["error"]["code"] == absent.json()["error"]["code"] == "TRANSFER_NOT_FOUND"


def fail_on(monkeypatch, code):
    original = AuditService.record_event

    async def fail_event(self, event_code, **kwargs):
        if event_code == code:
            raise RuntimeError("synthetic Stage 16 audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)


async def snapshot(w, admission):
    async with w.env.database.session_factory() as db, db.begin():
        transfers = [
            (row.status, row.transfer_date, row.outcome_date, row.updated_at)
            for row in await db.scalars(
                select(ComponentTransfer).order_by(ComponentTransfer.created_at)
            )
        ]
        enrollments = [
            (row.id, row.ended_on, row.ended_by_user_id)
            for row in await db.scalars(
                select(ComponentEnrollment).order_by(ComponentEnrollment.created_at)
            )
        ]
        episodes = [
            (row.id, row.closed_on)
            for row in await db.scalars(select(CmamEpisode).order_by(CmamEpisode.created_at))
        ]
        admissions = await db.scalar(select(func.count()).select_from(OtpAdmission))
        exits = [(row.id, row.exit_date) for row in await db.scalars(select(OtpExitRecord))]
        audit = await db.scalar(select(func.count()).select_from(AuditEvent))
    return transfers, enrollments, episodes, admissions, exits, audit


async def prepared(w, kind):
    """Set up the state just before the mutation under test; return (admission, call)."""
    _, admission = await admitted(w)
    if kind in {"record", "refusal"}:
        path = "transfers" if kind == "record" else "transfer-refusals"
        body = (
            transfer_body(w)
            if kind == "record"
            else {"transfer_date": "2025-03-20", "reason_codes": ["anorexia"]}
        )
        return admission, ("POST", f"{OTP}/{admission['id']}/{path}", body, w.worker_headers)
    to = "outpatient_care" if kind == "receive" else "inpatient_care"
    slip = (await send(w, admission["id"], to=to)).json()
    if kind == "receive":
        return admission, (
            "POST",
            f"{TRANSFERS}/{slip['id']}/otp-admission",
            {"admission_date": "2025-03-25"},
            w.dest_headers,
        )
    if kind == "arrival":
        return admission, (
            "POST",
            f"{TRANSFERS}/{slip['id']}/arrival",
            {"arrived_on": "2025-03-21"},
            w.dest_headers,
        )
    if kind == "not_arrived":
        return admission, ("POST", f"{TRANSFERS}/{slip['id']}/not-arrived", {}, w.worker_headers)
    if kind == "death":
        return admission, (
            "POST",
            f"{TRANSFERS}/{slip['id']}/death-in-transit",
            {"died_on": "2025-03-21"},
            w.worker_headers,
        )
    if kind == "cancel":
        return admission, (
            "POST",
            f"{TRANSFERS}/{slip['id']}/cancel",
            {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "x"},
            w.worker_headers,
        )
    if kind == "correct":
        return admission, (
            "PATCH",
            f"{TRANSFERS}/{slip['id']}",
            {"expected_updated_at": slip["updated_at"], "transfer_date": "2025-03-18"},
            w.worker_headers,
        )
    if kind == "correct_death":
        died = (await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-21"})).json()
        return admission, (
            "PATCH",
            f"{TRANSFERS}/{slip['id']}",
            {"expected_updated_at": died["updated_at"], "died_on": "2025-03-23"},
            w.worker_headers,
        )
    if kind == "return":
        await act(w, slip["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
        return admission, (
            "POST",
            f"{TRANSFERS}/{slip['id']}/return-to-otp",
            {
                "transfer_date": "2025-04-01",
                "reason_codes": ["good_appetite"],
                "destination_location_id": w.nodes["af"]["id"],
            },
            w.dest_headers,
        )
    if kind == "slip_view":
        return admission, ("GET", f"{TRANSFERS}/{slip['id']}", None, w.dest_headers)
    raise AssertionError(kind)


@pytest.mark.parametrize(
    ("kind", "failing"),
    [
        ("record", EventCode.CMAM_TRANSFER_RECORDED),
        ("record", EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED),
        ("refusal", EventCode.CMAM_TRANSFER_RECORDED),
        ("return", EventCode.CMAM_TRANSFER_RECORDED),
        ("receive", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("receive", EventCode.OTP_ADMISSION_CREATED),
        ("arrival", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("not_arrived", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("death", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("death", EventCode.OTP_EXIT_RECORDED),
        ("death", EventCode.CMAM_EPISODE_CLOSED),
        ("cancel", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("cancel", EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED),
        ("correct", EventCode.CMAM_TRANSFER_CORRECTED),
        ("correct", EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED),
        ("correct_death", EventCode.CMAM_TRANSFER_CORRECTED),
        ("correct_death", EventCode.OTP_EXIT_CORRECTED),
        ("correct_death", EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED),
        ("slip_view", EventCode.CMAM_TRANSFER_SLIP_VIEWED),
    ],
)
async def test_audit_failure_rolls_back_every_mutation(world, monkeypatch, kind, failing):
    w = await sites(world)
    admission, (method, path, body, headers) = await prepared(w, kind)
    before = await snapshot(w, admission)
    fail_on(monkeypatch, failing)
    kwargs = {"json": body} if body is not None else {}
    response = await w.env.client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == 500, response.text
    assert await snapshot(w, admission) == before


async def test_persistence_failure_rolls_back_transfer_and_enrollment(world, request):
    w = await sites(world)
    _, admission = await admitted(w)

    def fail_flush(session, _flush_context, _instances):
        if any(isinstance(instance, ComponentTransfer) for instance in session.new):
            raise RuntimeError("synthetic transfer persistence failure")

    event.listen(Session, "before_flush", fail_flush)
    request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_flush))
    response = await w.env.client.post(
        f"{OTP}/{admission['id']}/transfers", headers=w.worker_headers, json=transfer_body(w)
    )
    assert response.status_code == 500
    after = await state(w, admission)
    assert (after.ended_on, after.transfers) == (None, 0)
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.in_(TRANSFER_EVENTS))
            )
            == 0
        )


async def test_transfer_guidance_lists_keys_verbatim_and_needs_transfers_read(world):
    w = world
    assert (await w.env.client.get(f"{GUIDANCE}/transfer")).status_code == 401
    await allow_otp(w, permissions=["otp.admissions.read", "patients.read"], code="no_read")
    denied = await w.env.client.get(f"{GUIDANCE}/transfer", headers=w.worker_headers)
    assert denied.status_code == 403
    await allow_otp(w, user=w.other.id, node="bf", permissions=["transfers.read"], code="reader")
    reader = await login(w.env, w.other.email)
    response = await w.env.client.get(f"{GUIDANCE}/transfer", headers=reader)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topic"] == "transfer" and body["component_code"] == "outpatient_care"
    assert "not applied to this child" in body["note"]
    assert [value["rule_key"] for value in body["values"]] == TRANSFER_KEYS
    schema = (await w.env.client.get("/openapi.json")).json()
    assert not schema["paths"][f"{GUIDANCE}/transfer"]["get"].get("parameters")
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("CLINICAL%"))
            )
            == 0
        )


async def test_openapi_lists_transfer_routes_and_no_delete(world):
    schema = (await world.env.client.get("/openapi.json")).json()
    paths = schema["paths"]
    expected = {
        "/api/v1/otp/admissions/{admission_id}/transfers": {"post"},
        "/api/v1/otp/admissions/{admission_id}/transfer-refusals": {"post"},
        "/api/v1/transfers": {"get"},
        "/api/v1/transfers/{transfer_id}": {"get", "patch"},
        "/api/v1/transfers/{transfer_id}/return-to-otp": {"post"},
        "/api/v1/transfers/{transfer_id}/otp-admission": {"post"},
        "/api/v1/transfers/{transfer_id}/arrival": {"post"},
        "/api/v1/transfers/{transfer_id}/not-arrived": {"post"},
        "/api/v1/transfers/{transfer_id}/death-in-transit": {"post"},
        "/api/v1/transfers/{transfer_id}/cancel": {"post"},
        "/api/v1/otp/guidance/transfer": {"get"},
    }
    for path, methods in expected.items():
        assert set(paths[path]) & {"get", "post", "patch", "put", "delete"} == methods, path
    # Stage 17 adds 12 paths (follow-up list, absences, attendance, home visits, defaulters,
    # death reports and follow-up guidance).
    # Stage 18 adds 2 (weight-for-height lookup and advisory warnings).
    # Stage 20 adds 3 (monthly report, trend and the children behind a number).
    assert len(paths) == 110
    for name in ("OtpTransferCreate", "TransferCorrection", "InboundOtpAdmissionCreate"):
        assert schema["components"]["schemas"][name].get("additionalProperties") is False
