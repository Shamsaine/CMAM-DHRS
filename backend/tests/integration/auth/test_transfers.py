"""Stage 16: referral and transfer between OTP sites and stabilisation care.

Recording (B), the transfer slip and cross-site access (C) and receiving (D). The origin OTP is
``af`` (the worker); the receiving site is ``bf`` (the other account); ``afl`` is a third site.
"""

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from test_locations import login
from test_otp_admissions import OTP, OTP_PERMISSIONS, allow_otp, otp_body
from test_otp_exits import (
    EPISODES,
    EXIT_ALL,
    RECORD_PERMISSIONS,
    VISIT_PERMISSIONS,
    admitted,
    error_code,
    events,
    new_child,
    record_exit,
)
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.cmam.models import (
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ComponentTransferReason,
)
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpExitRecord, OtpFollowUpVisit
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
TRANSFERS = "/api/v1/transfers"
PATIENTS = "/api/v1/patients"
HISTORY = "/api/v1/otp/patients"
TRANSFER_PERMISSIONS = [
    "transfers.read",
    "transfers.create",
    "transfers.receive",
    "transfers.record_outcome",
    "transfers.correct",
]
HIV = "otp.hiv_status.read"
ORIGIN_ALL = (
    EXIT_ALL
    + RECORD_PERMISSIONS
    + ["otp.assessments.correct", "otp.treatments.correct"]
    + TRANSFER_PERMISSIONS
    + [HIV, "cmam.episodes.close"]
)
DESTINATION_ALL = (
    OTP_PERMISSIONS
    + VISIT_PERMISSIONS
    + ["otp.exits.read", "otp.exits.create", "patients.read", "cmam.episodes.close"]
    + TRANSFER_PERMISSIONS
)
SLIP_KEYS = {
    "id",
    "status",
    "from_component_code",
    "to_component_code",
    "transfer_date",
    "outcome_date",
    "days_since_transfer",
    "origin",
    "destination",
    "parent_transfer_id",
    "child",
    "otp_registration_number",
    "otp_admission_date",
    "otp_admission_data",
    "condition_on_transfer",
    "reasons",
    "other_reason_as_recorded",
    "treatment_given_as_recorded",
    "comments_as_recorded",
    "transport_as_recorded",
    "receiving_facility_called",
    "refusal_reason_as_recorded",
    "cancellation_reason_as_recorded",
    "routine_medicines",
    "hints",
    "created_at",
    "updated_at",
}
LIST_KEYS = {
    "id",
    "status",
    "from_component_code",
    "to_component_code",
    "transfer_date",
    "outcome_date",
    "days_since_transfer",
    "origin",
    "destination",
    "child",
    "otp_registration_number",
}
CHILD_KEYS = {
    "first_name",
    "middle_name",
    "last_name",
    "sex",
    "date_of_birth",
    "age_months_at_otp_admission",
}
# Values that must never appear in transfer audit metadata.
FORBIDDEN_IN_AUDIT = (
    "pending",
    "refused",
    "arrived",
    "died",
    "cancelled",
    "anorexia",
    "good_appetite",
    "Family moved",
    "Unregistered Clinic",
    "Severe vomiting",
    "Mother declined",
    "7.100",
    "amoxicillin",
    "art",
    "cotrimoxazole",
    "hiv",
)


# Helpers ------------------------------------------------------------------------------------


async def sites(w, *, origin=None, destination=None):
    """Origin staff at af (worker) and receiving staff at bf (other account)."""
    await allow_otp(w, permissions=origin or ORIGIN_ALL, code="origin_staff")
    await allow_otp(
        w,
        user=w.other.id,
        node="bf",
        permissions=destination or DESTINATION_ALL,
        code="destination_staff",
    )
    w.dest_headers = await login(w.env, w.other.email)
    return w


async def third_site(w, account_factory, *, permissions=None, node="afl", code="third_staff"):
    account = await account_factory(f"{code}@example.com")
    await allow_otp(
        w, user=account.id, node=node, permissions=permissions or DESTINATION_ALL, code=code
    )
    return await login(w.env, account.email)


def transfer_body(w, *, to="outpatient_care", dest="bf", **changes):
    body = {"to_component_code": to, "transfer_date": "2025-03-20"}
    if dest is not None:
        body["destination_location_id"] = w.nodes[dest]["id"]
    if to == "inpatient_care":
        body["reason_codes"] = ["anorexia"]
    else:
        body["other_reason_as_recorded"] = "Family moved to Kano"
    body.update(changes)
    return body


async def send(w, admission_id, *, expected=201, headers=None, **changes):
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/transfers",
        headers=headers or w.worker_headers,
        json=transfer_body(w, **changes),
    )
    assert response.status_code == expected, response.text
    return response


async def refuse(w, admission_id, *, expected=201, headers=None, **changes):
    body = {"transfer_date": "2025-03-20", "reason_codes": ["anorexia"], **changes}
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/transfer-refusals",
        headers=headers or w.worker_headers,
        json=body,
    )
    assert response.status_code == expected, response.text
    return response


async def act(w, transfer_id, action, body, *, expected=200, headers=None):
    response = await w.env.client.post(
        f"{TRANSFERS}/{transfer_id}/{action}", headers=headers or w.worker_headers, json=body
    )
    if expected is not None:
        assert response.status_code == expected, response.text
    return response


async def receive(w, transfer_id, *, expected=201, headers=None, **body):
    payload = {"admission_date": "2025-03-25", **body}
    return await act(
        w,
        transfer_id,
        "otp-admission",
        payload,
        expected=expected,
        headers=headers or w.dest_headers,
    )


async def return_to_otp(w, parent_id, *, expected=201, headers=None, dest="af", **changes):
    body = {
        "transfer_date": "2025-04-01",
        "reason_codes": ["good_appetite"],
        "destination_location_id": w.nodes[dest]["id"],
        **changes,
    }
    return await act(
        w, parent_id, "return-to-otp", body, expected=expected, headers=headers or w.dest_headers
    )


async def state(w, admission):
    async with w.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        episode = await db.get(CmamEpisode, enrollment.episode_id)
        exits = await db.scalar(
            select(func.count())
            .select_from(OtpExitRecord)
            .where(OtpExitRecord.otp_admission_id == UUID(admission["id"]))
        )
        transfers = await db.scalar(
            select(func.count())
            .select_from(ComponentTransfer)
            .where(ComponentTransfer.episode_id == episode.id)
        )
        return SimpleNamespace(
            ended_on=enrollment.ended_on,
            ended_by=enrollment.ended_by_user_id,
            closed_on=episode.closed_on,
            exits=exits,
            transfers=transfers,
        )


async def transfer_row(w, transfer_id):
    async with w.env.database.session_factory() as db, db.begin():
        return await db.get(ComponentTransfer, UUID(str(transfer_id)))


def assert_safe(details):
    serialized = json.dumps(details, sort_keys=True).lower()
    for value in FORBIDDEN_IN_AUDIT:
        assert f'"{value.lower()}' not in serialized and value.lower() + '"' not in serialized, (
            value
        )
    allowed = {
        "transfer_id",
        "patient_id",
        "episode_id",
        "source_enrollment_id",
        "parent_transfer_id",
        "origin_location_id",
        "destination_location_id",
        "component_enrollment_id",
        "otp_admission_id",
        "changed_fields",
    }
    assert set(details) <= allowed, set(details) - allowed


async def sent_to_sc(w, **changes):
    """An admitted child at af sent to the SC at bf, arrived there."""
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care", **changes)).json()
    await act(w, slip["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    return child, admission, slip


# B. Recording -------------------------------------------------------------------------------


@pytest.mark.parametrize("target", ["inpatient_care", "outpatient_care"])
async def test_transfer_ends_enrollment_keeps_episode_and_creates_no_exit(world, target):
    w = await sites(world)
    _, admission = await admitted(w)
    response = await send(w, admission["id"], to=target)
    slip = response.json()
    assert set(slip) == SLIP_KEYS
    assert slip["status"] == "pending" and slip["outcome_date"] is None
    assert (slip["from_component_code"], slip["to_component_code"]) == ("outpatient_care", target)
    assert slip["origin"] == {
        "location_id": w.nodes["af"]["id"],
        "name": "Synthetic af",
        "registered": True,
    }
    assert slip["destination"]["location_id"] == w.nodes["bf"]["id"]
    assert slip["days_since_transfer"] == (utc_now().date() - date(2025, 3, 20)).days
    after = await state(w, admission)
    assert after.ended_on == date(2025, 3, 20) and after.ended_by == w.worker.id
    assert after.closed_on is None and after.exits == 0 and after.transfers == 1
    recorded = await events(w, EventCode.CMAM_TRANSFER_RECORDED, slip["id"])
    assert len(recorded) == 1
    assert_safe(recorded[0].details)
    assert recorded[0].details["otp_admission_id"] == admission["id"]
    assert len(await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED)) == 1
    assert await events(w, EventCode.OTP_EXIT_RECORDED) == []
    assert await events(w, EventCode.CMAM_EPISODE_CLOSED) == []
    # An ordinary exit stays refused: the enrollment has ended.
    refused = await record_exit(w, admission["id"], expected=409)
    assert error_code(refused) == "OTP_EXIT_ENROLLMENT_ENDED"


async def test_refusal_changes_nothing_repeats_and_is_only_for_inpatient(world):
    w = await sites(world)
    _, admission = await admitted(w)
    visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-17", "visit_outcome_code": "refused_inpatient_care"},
    )
    assert visit.status_code == 201, visit.text
    before = await state(w, admission)
    first = (
        await refuse(
            w,
            admission["id"],
            refusal_reason_as_recorded="Mother declined",
            follow_up_visit_id=visit.json()["id"],
        )
    ).json()
    assert first["status"] == "refused" and first["destination"] is None
    assert first["hints"] == [] and first["refusal_reason_as_recorded"] == "Mother declined"
    second = (await refuse(w, admission["id"], transfer_date="2025-03-18")).json()
    assert second["status"] == "refused"
    after = await state(w, admission)
    assert (
        (after.ended_on, after.closed_on, after.exits)
        == (None, None, 0)
        == (
            before.ended_on,
            before.closed_on,
            before.exits,
        )
    )
    async with w.env.database.session_factory() as db, db.begin():
        visits = await db.scalar(
            select(func.count())
            .select_from(OtpFollowUpVisit)
            .where(OtpFollowUpVisit.otp_admission_id == UUID(admission["id"]))
        )
    assert visits == 1
    # The refusal path is outpatient -> inpatient only: no target can be chosen.
    extra = await refuse(w, admission["id"], expected=422, to_component_code="outpatient_care")
    assert extra.status_code == 422
    # A refusal before the date of a later visit is still accepted (refusals do not end care),
    # and a real transfer remains possible afterwards.
    await send(w, admission["id"], to="inpatient_care", transfer_date="2025-03-19")
    assert len(await events(w, EventCode.CMAM_TRANSFER_RECORDED)) == 3
    assert await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED) != []


async def test_recording_validation_refuses_without_side_effects(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-17"},
    )
    _, other = await admitted(w)
    foreign = await w.env.client.post(
        f"{OTP}/{other['id']}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
    )
    future = (utc_now().date() + timedelta(days=1)).isoformat()
    async with w.env.database.session_factory() as db, db.begin():
        inactive = await db.get(Location, UUID(w.nodes["afl"]["id"]))
        inactive.is_active = False
    cases = [
        ({"transfer_date": "2025-03-01"}, 400, "TRANSFER_DATE_INVALID"),
        ({"transfer_date": future}, 400, "TRANSFER_DATE_INVALID"),
        ({"transfer_date": "2025-03-16"}, 400, "TRANSFER_DATE_INVALID"),
        ({"to": "inpatient_care", "reason_codes": []}, 400, "TRANSFER_REASON_INVALID"),
        (
            {"to": "inpatient_care", "reason_codes": ["good_appetite"]},
            400,
            "OTP_REFERENCE_VALUE_INVALID",
        ),
        ({"to": "inpatient_care", "reason_codes": ["other"]}, 400, "TRANSFER_REASON_INVALID"),
        (
            {"to": "inpatient_care", "reason_codes": ["anorexia"], "other_reason_as_recorded": "x"},
            400,
            "TRANSFER_REASON_INVALID",
        ),
        ({"reason_codes": ["anorexia"]}, 400, "TRANSFER_REASON_INVALID"),
        ({"other_reason_as_recorded": None}, 400, "TRANSFER_REASON_INVALID"),
        ({"dest": "af"}, 400, "TRANSFER_DESTINATION_INVALID"),
        ({"dest": "afl"}, 400, "TRANSFER_DESTINATION_INVALID"),
        ({"destination_location_id": str(uuid4())}, 400, "TRANSFER_DESTINATION_INVALID"),
        ({"follow_up_visit_id": foreign.json()["id"]}, 400, "TRANSFER_FOLLOW_UP_VISIT_INVALID"),
        ({"follow_up_visit_id": str(uuid4())}, 400, "TRANSFER_FOLLOW_UP_VISIT_INVALID"),
        ({"oedema_code": "plus_plus_plus_plus"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"appetite_test_code": "excellent"}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"dest": None}, 422, None),
        ({"destination_name_as_recorded": "Both"}, 422, None),
        ({"to": "supplementary_feeding"}, 422, None),
        ({"wfh_value": "-3.1"}, 422, None),
        ({"muac_mm": "110.5"}, 422, None),
        ({"status": "arrived"}, 422, None),
        ({"source_enrollment_id": str(uuid4())}, 422, None),
        ({"to": "inpatient_care", "reason_codes": ["anorexia", "anorexia"]}, 422, None),
    ]
    for changes, status, code in cases:
        response = await send(w, admission["id"], expected=status, **changes)
        if code:
            assert error_code(response) == code, changes
        # Errors never echo submitted values.
        assert "Family moved" not in response.text and "plus_plus_plus_plus" not in response.text
    after = await state(w, admission)
    assert (after.ended_on, after.transfers) == (None, 0)
    assert await events(w, EventCode.CMAM_TRANSFER_RECORDED) == []
    # OTP -> SC may name the origin's own location: one hospital can hold both services.
    same = (await send(w, admission["id"], to="inpatient_care", dest="af")).json()
    assert same["destination"]["location_id"] == w.nodes["af"]["id"]


async def test_unregistered_destination_condition_fields_and_visit_hint(world):
    w = await sites(world)
    _, admission = await admitted(w)
    visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-17", "visit_outcome_code": "absent"},
    )
    assert visit.status_code == 201, visit.text
    slip = (
        await send(
            w,
            admission["id"],
            to="inpatient_care",
            dest=None,
            destination_name_as_recorded="Unregistered Clinic",
            reason_codes=["anorexia", "other"],
            other_reason_as_recorded="Severe vomiting",
            weight_kg="7.100",
            height_length_cm="71.0",
            muac_mm=108,
            wfh_value="-3.600",
            wfh_reference_standard="who_z_score",
            oedema_code="plus",
            appetite_test_code="poor",
            treatment_given_as_recorded="Amoxicillin started",
            comments_as_recorded="Refer urgently",
            transport_as_recorded="Motorbike, 10:00, stable",
            receiving_facility_called=True,
            follow_up_visit_id=visit.json()["id"],
        )
    ).json()
    assert slip["destination"] == {
        "location_id": None,
        "name": "Unregistered Clinic",
        "registered": False,
    }
    assert [reason["code"] for reason in slip["reasons"]] == ["anorexia", "other"]
    condition = slip["condition_on_transfer"]
    assert condition["muac_mm"] == 108 and condition["oedema"]["code"] == "plus"
    assert condition["appetite_test"]["code"] == "poor"
    assert slip["receiving_facility_called"] is True
    assert [hint["code"] for hint in slip["hints"]] == ["VISIT_OUTCOME_DIFFERS"]
    # The hint never blocks and never changes the visit; no transfer is created from a visit.
    async with w.env.database.session_factory() as db, db.begin():
        stored = await db.get(OtpFollowUpVisit, UUID(visit.json()["id"]))
        assert stored.visit_outcome_id is not None
    _, other = await admitted(w)
    matching = await w.env.client.post(
        f"{OTP}/{other['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-17", "visit_outcome_code": "transferred_to_inpatient"},
    )
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentTransfer)
                .where(
                    ComponentTransfer.source_enrollment_id
                    == UUID(other["component_enrollment"]["id"])
                )
            )
            == 0
        )
    matched = (
        await send(w, other["id"], to="inpatient_care", follow_up_visit_id=matching.json()["id"])
    ).json()
    assert matched["hints"] == []
    # OTP to OTP has no legend code, so it never gives a hint.
    _, third = await admitted(w)
    visit3 = await w.env.client.post(
        f"{OTP}/{third['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-17", "visit_outcome_code": "absent"},
    )
    otp = (await send(w, third["id"], follow_up_visit_id=visit3.json()["id"])).json()
    assert otp["hints"] == [] and otp["reasons"] == []
    assert otp["other_reason_as_recorded"] == "Family moved to Kano"


async def test_second_transfer_and_concurrent_double_submission(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await send(w, admission["id"])
    again = await send(w, admission["id"], expected=409)
    assert error_code(again) == "TRANSFER_ENROLLMENT_ENDED"
    refusal = await refuse(w, admission["id"], expected=409)
    assert error_code(refusal) == "TRANSFER_ENROLLMENT_ENDED"

    _, racing = await admitted(w)
    results = await asyncio.gather(
        w.env.client.post(
            f"{OTP}/{racing['id']}/transfers",
            headers=w.worker_headers,
            json=transfer_body(w),
        ),
        w.env.client.post(
            f"{OTP}/{racing['id']}/transfers",
            headers=w.worker_headers,
            json=transfer_body(w, to="inpatient_care"),
        ),
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert error_code(loser) in {"TRANSFER_ENROLLMENT_ENDED", "TRANSFER_ALREADY_RECORDED"}
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(ComponentTransfer)) == 2
    assert len(await events(w, EventCode.CMAM_TRANSFER_RECORDED)) == 2


async def test_transfer_racing_exit_and_manual_close_gives_one_consistent_result(world):
    w = await sites(world)
    _, admission = await admitted(w)
    transfer, exit_ = await asyncio.gather(
        w.env.client.post(
            f"{OTP}/{admission['id']}/transfers", headers=w.worker_headers, json=transfer_body(w)
        ),
        w.env.client.post(
            f"{OTP}/{admission['id']}/exit",
            headers=w.worker_headers,
            json={"exit_category_code": "recovered", "exit_date": "2025-03-20"},
        ),
    )
    assert sorted([transfer.status_code, exit_.status_code]) == [201, 409]
    after = await state(w, admission)
    assert after.ended_on == date(2025, 3, 20)
    if transfer.status_code == 201:
        assert (after.exits, after.transfers, after.closed_on) == (0, 1, None)
    else:
        assert (after.exits, after.transfers, after.closed_on) == (1, 0, date(2025, 3, 20))

    # Transfer racing with a manual close of an Episode whose only active care is OTP: the
    # close needs no active enrollment, so it can only win after a transfer, and then a pending
    # transfer refuses it.
    _, second = await admitted(w)
    close = f"{EPISODES}/{second['episode']['id']}/close"
    transfer, closed = await asyncio.gather(
        w.env.client.post(
            f"{OTP}/{second['id']}/transfers", headers=w.worker_headers, json=transfer_body(w)
        ),
        w.env.client.post(close, headers=w.worker_headers, json={"closed_on": "2025-03-21"}),
    )
    assert transfer.status_code == 201, transfer.text
    assert closed.status_code == 409
    assert error_code(closed) in {"CMAM_ACTIVE_ENROLLMENTS_REMAIN", "CMAM_TRANSFER_PENDING"}
    assert (await state(w, second)).closed_on is None


async def test_new_records_refused_after_transfer_but_corrections_allowed(world):
    w = await sites(world)
    _, admission = await admitted(w)
    visit = (
        await w.env.client.post(
            f"{OTP}/{admission['id']}/visits",
            headers=w.worker_headers,
            json={"visit_date": "2025-03-10"},
        )
    ).json()
    treatment = (
        await w.env.client.post(
            f"{OTP}/{admission['id']}/treatments",
            headers=w.worker_headers,
            json={"medication_code": "amoxicillin", "given_on": "2025-03-04"},
        )
    ).json()
    await send(w, admission["id"])
    new_visit = await w.env.client.post(
        f"{OTP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-03-20"},
    )
    assert new_visit.status_code == 409 and error_code(new_visit) == "OTP_VISIT_ENROLLMENT_ENDED"
    new_treatment = await w.env.client.post(
        f"{OTP}/{admission['id']}/treatments",
        headers=w.worker_headers,
        json={"medication_code": "amoxicillin", "given_on": "2025-03-20"},
    )
    assert new_treatment.status_code == 409
    assert error_code(new_treatment) == "OTP_TREATMENT_ENROLLMENT_ENDED"
    corrected_visit = await w.env.client.patch(
        f"/api/v1/otp/visits/{visit['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": visit["updated_at"], "visit_date": "2025-03-11"},
    )
    assert corrected_visit.status_code == 200, corrected_visit.text
    corrected_treatment = await w.env.client.patch(
        f"/api/v1/otp/treatments/{treatment['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": treatment["updated_at"], "dosage_as_recorded": "250 mg"},
    )
    assert corrected_treatment.status_code == 200, corrected_treatment.text


async def test_sfp_enrollment_in_same_episode_is_untouched(world):
    w = await sites(world)
    await allow_sfp(w, permissions=SFP_CREATE_READ, code="sfp_staff")
    child = await new_child(w)
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201, sfp.text
    sfp_enrollment = sfp.json()["component_enrollment"]["id"]
    otp = await w.env.client.post(OTP, headers=w.worker_headers, json=otp_body(w, child["id"]))
    assert otp.status_code == 201, otp.text
    assert otp.json()["episode"]["id"] == sfp.json()["episode"]["id"]
    await send(w, otp.json()["id"], to="inpatient_care")
    async with w.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(ComponentEnrollment, UUID(sfp_enrollment))
        assert enrollment.ended_on is None


# C. Slip and access -------------------------------------------------------------------------


async def create_hiv_and_routine_medicines(w, admission_id):
    for body in (
        {
            "medication_code": "amoxicillin",
            "given_on": "2025-03-04",
            "dosage_as_recorded": "250 mg",
        },
        {"medication_code": "art", "given_on": "2025-03-05"},
        {"medication_code": "cotrimoxazole_prophylaxis", "given_on": "2025-03-05"},
    ):
        response = await w.env.client.post(
            f"{OTP}/{admission_id}/treatments", headers=w.worker_headers, json=body
        )
        assert response.status_code == 201, response.text


async def test_destination_sees_only_the_slip_not_the_patient(world):
    w = await sites(world)
    child, admission = await admitted(w)
    await create_hiv_and_routine_medicines(w, admission["id"])
    slip = (await send(w, admission["id"])).json()

    listing = await w.env.client.get(TRANSFERS, headers=w.dest_headers)
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 1 and set(body["items"][0]) == LIST_KEYS
    item = body["items"][0]
    assert set(item["child"]) == CHILD_KEYS
    assert item["otp_registration_number"] == "OTP-REG-7731"
    incoming = (
        await w.env.client.get(TRANSFERS, headers=w.dest_headers, params={"direction": "incoming"})
    ).json()
    outgoing = (
        await w.env.client.get(TRANSFERS, headers=w.dest_headers, params={"direction": "outgoing"})
    ).json()
    assert (incoming["total"], outgoing["total"]) == (1, 0)

    opened = await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)
    assert opened.status_code == 200, opened.text
    detail = opened.json()
    assert set(detail) == SLIP_KEYS and set(detail["child"]) == CHILD_KEYS
    assert detail["child"]["first_name"] == child["first_name"]
    assert detail["otp_admission_date"] == "2025-03-03"
    assert detail["otp_admission_data"]["muac_mm"] == 114
    assert [m["medication"]["code"] for m in detail["routine_medicines"]] == ["amoxicillin"]
    assert detail["routine_medicines"][0]["dosage_as_recorded"] == "250 mg"
    text = opened.text.lower()
    for forbidden in (
        "caregiver",
        "phone",
        "address",
        "visit",
        "assessment",
        "exit",
        "episode",
        "hiv",
        'art"',
        "cotrimoxazole",
        "patient_id",
        "admission_id",
        "omitted",
        "hidden",
    ):
        assert forbidden not in text, forbidden

    # The Patient, Episode and admission stay hidden at the destination.
    assert (
        await w.env.client.get(f"{PATIENTS}/{child['id']}", headers=w.dest_headers)
    ).status_code == 404
    assert (
        await w.env.client.get(f"{EPISODES}/{admission['episode']['id']}", headers=w.dest_headers)
    ).status_code == 404
    assert (
        await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.dest_headers)
    ).status_code == 404
    assert (
        await w.env.client.get(
            f"{HISTORY}/{child['id']}/admissions-history", headers=w.dest_headers
        )
    ).status_code == 404
    patients = (await w.env.client.get(PATIENTS, headers=w.dest_headers)).json()
    assert patients["total"] == 0

    # One slip-viewed event per cross-site opening; none for the origin, which sees the Patient.
    await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)
    viewed = await events(w, EventCode.CMAM_TRANSFER_SLIP_VIEWED, slip["id"])
    assert len(viewed) == 2
    assert_safe(viewed[0].details)
    assert viewed[0].actor_user_id == w.other.id
    assert str(viewed[0].location_id) == w.nodes["bf"]["id"]
    origin_view = await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.worker_headers)
    assert origin_view.status_code == 200
    assert len(await events(w, EventCode.CMAM_TRANSFER_SLIP_VIEWED, slip["id"])) == 2


async def test_slip_excludes_hiv_records_even_for_hiv_permission_holders(world, account_factory):
    w = await sites(world, destination=DESTINATION_ALL + [HIV])
    _, admission = await admitted(w)
    await create_hiv_and_routine_medicines(w, admission["id"])
    slip = (await send(w, admission["id"])).json()
    for headers in (w.worker_headers, w.dest_headers):
        detail = (await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=headers)).json()
        codes = [m["medication"]["code"] for m in detail["routine_medicines"]]
        assert codes == ["amoxicillin"]
        lowered = json.dumps(detail).lower()
        assert "cotrimoxazole" not in lowered and '"art"' not in lowered and "hiv" not in lowered
    # Medicines are read live: a correction to the source record shows on the slip.
    async with w.env.database.session_factory() as db, db.begin():
        admission_row = await db.get(OtpAdmission, UUID(admission["id"]))
        admission_row.otp_registration_number = "OTP-REG-9000"
    detail = (await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)).json()
    assert detail["otp_registration_number"] == "OTP-REG-9000"


async def test_third_site_refused_cancelled_and_patient_filter(world, account_factory):
    w = await sites(world)
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    third = await third_site(w, account_factory)
    assert (await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=third)).status_code == 404
    assert (await w.env.client.get(TRANSFERS, headers=third)).json()["total"] == 0
    # Filtering by the hidden Patient's id confirms nothing: an empty page, as for a random id.
    for patient_id in (child["id"], str(uuid4())):
        page = await w.env.client.get(TRANSFERS, headers=third, params={"patient_id": patient_id})
        assert page.status_code == 200 and page.json()["total"] == 0
    visible = await w.env.client.get(
        TRANSFERS, headers=w.dest_headers, params={"patient_id": child["id"]}
    )
    assert visible.json()["total"] == 1

    # Cancelled: hidden from the destination (404), still visible to the origin.
    await act(
        w,
        slip["id"],
        "cancel",
        {"cancelled_on": "2025-03-21", "cancellation_reason_as_recorded": "Caregiver returned"},
    )
    assert (
        await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)
    ).status_code == 404
    assert (await w.env.client.get(TRANSFERS, headers=w.dest_headers)).json()["total"] == 0
    origin = (await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.worker_headers)).json()
    assert origin["status"] == "cancelled"
    # Refused: never visible to the named destination.
    refusal = (await refuse(w, admission["id"], destination_location_id=w.nodes["bf"]["id"])).json()
    assert (
        await w.env.client.get(f"{TRANSFERS}/{refusal['id']}", headers=w.dest_headers)
    ).status_code == 404
    statuses = (
        await w.env.client.get(TRANSFERS, headers=w.worker_headers, params={"status": "refused"})
    ).json()
    assert [item["id"] for item in statuses["items"]] == [refusal["id"]]
    dated = (
        await w.env.client.get(
            TRANSFERS,
            headers=w.worker_headers,
            params={"transfer_date_from": "2025-03-21", "transfer_date_to": "2025-03-30"},
        )
    ).json()
    assert dated["total"] == 0
    bad = await w.env.client.get(
        TRANSFERS,
        headers=w.worker_headers,
        params={"transfer_date_from": "2025-03-21", "transfer_date_to": "2025-03-01"},
    )
    assert bad.status_code == 422


async def test_unregistered_destination_has_no_reader(world, account_factory):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (
        await send(
            w, admission["id"], dest=None, destination_name_as_recorded="Unregistered Clinic"
        )
    ).json()
    assert (await w.env.client.get(TRANSFERS, headers=w.dest_headers)).json()["total"] == 0
    assert (
        await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)
    ).status_code == 404
    reader = await third_site(w, account_factory, permissions=["transfers.read"], code="anyone")
    assert (await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=reader)).status_code == 404


# D. Receiving -------------------------------------------------------------------------------


async def test_otp_receives_in_same_episode_and_patient_becomes_visible(world):
    w = await sites(world)
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    received = (await receive(w, slip["id"], otp_registration_number="BF-0042")).json()
    assert set(received) == {
        "transfer",
        "admission",
        "new_episode_opened",
        "registration_number_on_slip",
    }
    assert received["new_episode_opened"] is False
    assert received["registration_number_on_slip"] == "OTP-REG-7731"
    new = received["admission"]
    assert new["episode"]["id"] == admission["episode"]["id"]
    assert new["component_enrollment"]["service_location"]["id"] == w.nodes["bf"]["id"]
    assert new["entry_category"]["code"] == "old_case"
    assert new["entry_subtype"]["code"] == "transfer_from_other_otp"
    assert new["otp_registration_number"] == "BF-0042"
    assert received["transfer"]["status"] == "arrived"
    assert received["transfer"]["outcome_date"] == "2025-03-25"
    row = await transfer_row(w, slip["id"])
    assert row.outcome_recorded_by_user_id == w.other.id
    async with w.env.database.session_factory() as db, db.begin():
        stored = await db.get(OtpAdmission, UUID(new["id"]))
        assert stored.inbound_transfer_id == UUID(slip["id"])
        assert stored.previous_otp_admission_id is None
    # The enrollment rule now makes the Patient visible at the receiving site.
    assert (
        await w.env.client.get(f"{PATIENTS}/{child['id']}", headers=w.dest_headers)
    ).status_code == 200
    detail = (await w.env.client.get(f"{OTP}/{new['id']}", headers=w.dest_headers)).json()
    assert detail["inbound_transfer_id"] == slip["id"]
    # The earlier admission at the origin stays hidden from the receiving site.
    assert (
        await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.dest_headers)
    ).status_code == 404
    created = await events(w, EventCode.OTP_ADMISSION_CREATED, new["id"])
    assert created[0].details["inbound_transfer_id"] == slip["id"]
    outcome = await events(w, EventCode.CMAM_TRANSFER_OUTCOME_RECORDED, slip["id"])
    assert len(outcome) == 1 and outcome[0].details["otp_admission_id"] == new["id"]
    assert_safe(outcome[0].details)
    again = await receive(w, slip["id"], expected=409)
    assert error_code(again) == "TRANSFER_STATUS_INVALID"


async def test_receive_entry_category_rules_and_dates(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    future = (utc_now().date() + timedelta(days=1)).isoformat()
    for body, status, code in (
        ({"entry_category_code": "new_case"}, 400, "TRANSFER_ENTRY_MISMATCH"),
        ({"entry_subtype_code": "from_stabilisation_care"}, 400, "TRANSFER_ENTRY_MISMATCH"),
        ({"admission_date": "2025-03-19"}, 400, "TRANSFER_DATE_INVALID"),
        ({"admission_date": future}, 400, None),
        ({"patient_id": str(uuid4())}, 422, None),
        ({"service_location_id": w.nodes["af"]["id"]}, 422, None),
        ({"inbound_transfer_id": slip["id"]}, 422, None),
    ):
        response = await receive(w, slip["id"], expected=status, **body)
        if code:
            assert error_code(response) == code, body
    assert (await transfer_row(w, slip["id"])).status == "pending"
    ok = (
        await receive(
            w,
            slip["id"],
            entry_category_code="old_case",
            entry_subtype_code="transfer_from_other_otp",
        )
    ).json()
    # Correcting the inbound admission keeps the entry fields consistent with the transfer.
    admission_id = ok["admission"]["id"]
    current = (await w.env.client.get(f"{OTP}/{admission_id}", headers=w.dest_headers)).json()
    mismatch = await w.env.client.patch(
        f"{OTP}/{admission_id}",
        headers=w.dest_headers,
        json={
            "expected_updated_at": current["updated_at"],
            "entry_subtype_code": "from_stabilisation_care",
        },
    )
    assert mismatch.status_code == 400 and error_code(mismatch) == "OTP_INBOUND_ENTRY_MISMATCH"
    # inbound_transfer_id is server-set: the ordinary create body refuses it.
    ordinary = await w.env.client.post(
        OTP,
        headers=w.dest_headers,
        json=otp_body(
            w,
            ok["admission"]["patient"]["id"],
            service_location_id=w.nodes["bf"]["id"],
            inbound_transfer_id=slip["id"],
        ),
    )
    assert ordinary.status_code == 422


async def test_full_loops_through_stabilisation_care_end_in_one_episode(world, account_factory):
    w = await sites(world)
    # OTP (af) -> SC (bf) -> same OTP (af), then a normal exit closes the one Episode.
    _, admission, to_sc = await sent_to_sc(w)
    back = (await return_to_otp(w, to_sc["id"])).json()
    assert (back["from_component_code"], back["to_component_code"]) == (
        "inpatient_care",
        "outpatient_care",
    )
    assert back["origin"]["location_id"] == w.nodes["bf"]["id"]
    assert back["parent_transfer_id"] == to_sc["id"]
    # The slip of a return carries the original OTP data through the parent transfer.
    assert back["otp_registration_number"] == "OTP-REG-7731"
    # The return is addressed to af: the original OTP receives it by admission.
    readmitted = (
        await receive(w, back["id"], headers=w.worker_headers, admission_date="2025-04-02")
    ).json()
    assert readmitted["admission"]["entry_subtype"]["code"] == "from_stabilisation_care"
    assert readmitted["admission"]["episode"]["id"] == admission["episode"]["id"]
    await record_exit(w, readmitted["admission"]["id"], exit_date="2025-05-01")
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(admission["episode"]["id"]))
        assert episode.closed_on == date(2025, 5, 1)
        assert (
            await db.scalar(
                select(func.count())
                .select_from(CmamEpisode)
                .where(CmamEpisode.patient_id == episode.patient_id)
            )
            == 1
        )

    # OTP (af) -> SC (bf) -> a different OTP (afl).
    third = await third_site(w, account_factory)
    _, admission2, to_sc2 = await sent_to_sc(w)
    back2 = (await return_to_otp(w, to_sc2["id"], dest="afl")).json()
    received = (await receive(w, back2["id"], headers=third, admission_date="2025-04-03")).json()
    assert (
        received["admission"]["component_enrollment"]["service_location"]["id"]
        == w.nodes["afl"]["id"]
    )
    exit_response = await w.env.client.post(
        f"{OTP}/{received['admission']['id']}/exit",
        headers=third,
        json={"exit_category_code": "recovered", "exit_date": "2025-05-02"},
    )
    assert exit_response.status_code == 201, exit_response.text
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(admission2["episode"]["id"]))
        assert episode.closed_on == date(2025, 5, 2)


async def test_return_rules_and_recording_on_behalf_of_an_sc(world):
    w = await sites(world)
    # An SC with no users here: the paper slip came back with the caregiver, and the sending
    # OTP records the return on the SC's behalf.
    _, admission = await admitted(w)
    to_sc = (
        await send(
            w,
            admission["id"],
            to="inpatient_care",
            dest=None,
            destination_name_as_recorded="Unregistered Clinic",
        )
    ).json()
    early = await return_to_otp(w, to_sc["id"], headers=w.worker_headers, expected=409)
    assert error_code(early) == "TRANSFER_PARENT_INVALID"
    await act(w, to_sc["id"], "arrival", {"arrived_on": "2025-03-22"})
    for changes, status, code in (
        ({"transfer_date": "2025-03-21"}, 400, "TRANSFER_DATE_INVALID"),
        ({"reason_codes": []}, 400, "TRANSFER_REASON_INVALID"),
        ({"reason_codes": ["anorexia"]}, 400, "OTP_REFERENCE_VALUE_INVALID"),
        ({"reason_codes": ["other"]}, 400, "TRANSFER_REASON_INVALID"),
    ):
        response = await return_to_otp(
            w, to_sc["id"], headers=w.worker_headers, expected=status, **changes
        )
        assert error_code(response) == code, changes
    back = (await return_to_otp(w, to_sc["id"], headers=w.worker_headers)).json()
    assert back["origin"] == {
        "location_id": None,
        "name": "Unregistered Clinic",
        "registered": False,
    }
    duplicate = await return_to_otp(w, to_sc["id"], headers=w.worker_headers, expected=409)
    assert error_code(duplicate) == "TRANSFER_ALREADY_RECORDED"
    # The sending OTP may also read and correct the return it recorded on the SC's behalf.
    corrected = await w.env.client.patch(
        f"{TRANSFERS}/{back['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": back["updated_at"], "comments_as_recorded": "Slip returned"},
    )
    assert corrected.status_code == 200, corrected.text
    # No enrollment ends for a return from the SC (none exists there).
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentEnrollment)
                .where(ComponentEnrollment.episode_id == UUID(admission["episode"]["id"]))
            )
            == 1
        )
    # A return to OTP is refused as a parent for another return, and for an OTP -> OTP parent.
    nested = await return_to_otp(w, back["id"], headers=w.worker_headers, expected=409)
    assert error_code(nested) == "TRANSFER_PARENT_INVALID"
    _, other = await admitted(w)
    otp_otp = (await send(w, other["id"])).json()
    wrong = await return_to_otp(w, otp_otp["id"], headers=w.worker_headers, expected=409)
    assert error_code(wrong) == "TRANSFER_PARENT_INVALID"


async def test_receive_after_not_arrived_and_after_episode_closed(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-28"})
    received = (await receive(w, slip["id"], admission_date="2025-04-02")).json()
    assert received["new_episode_opened"] is False
    assert received["transfer"]["status"] == "arrived"

    # Staff closed the Episode after "not arrived": receiving opens a new Episode.
    _, second = await admitted(w)
    slip2 = (await send(w, second["id"])).json()
    await act(w, slip2["id"], "not-arrived", {})
    close = await w.env.client.post(
        f"{EPISODES}/{second['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-03-25"},
    )
    assert close.status_code == 200, close.text
    received2 = (await receive(w, slip2["id"], admission_date="2025-04-05")).json()
    assert received2["new_episode_opened"] is True
    assert received2["admission"]["episode"]["id"] != second["episode"]["id"]
    async with w.env.database.session_factory() as db, db.begin():
        old = await db.get(CmamEpisode, UUID(second["episode"]["id"]))
        assert old.closed_on == date(2025, 3, 25)


async def test_concurrent_receive_wrong_destination_and_missing_admission_permission(
    world, account_factory
):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    results = await asyncio.gather(
        receive(w, slip["id"], expected=None), receive(w, slip["id"], expected=None)
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OtpAdmission)
                .where(OtpAdmission.inbound_transfer_id == UUID(slip["id"]))
            )
            == 1
        )

    _, second = await admitted(w)
    slip2 = (await send(w, second["id"])).json()
    # A site the transfer is not addressed to cannot find it.
    third = await third_site(w, account_factory)
    assert (await receive(w, slip2["id"], headers=third, expected=404)).status_code == 404
    # The destination needs otp.admissions.create too.
    limited = await third_site(
        w,
        account_factory,
        node="bf",
        permissions=["transfers.read", "transfers.receive", "patients.read"],
        code="receiver_only",
    )
    denied = await receive(w, slip2["id"], headers=limited, expected=403)
    assert denied.status_code == 403
    # An SC destination is not received by OTP admission.
    _, third_child = await admitted(w)
    to_sc = (await send(w, third_child["id"], to="inpatient_care")).json()
    not_otp = await receive(w, to_sc["id"], expected=409)
    assert error_code(not_otp) == "TRANSFER_RECEIVE_NOT_ALLOWED"


async def test_ordinary_admission_refused_while_transfer_unresolved(world):
    w = await sites(world)
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    # The receiving site cannot see the Patient through the ordinary path at all.
    hidden = await w.env.client.post(
        OTP,
        headers=w.dest_headers,
        json=otp_body(
            w, child["id"], service_location_id=w.nodes["bf"]["id"], admission_date="2025-03-24"
        ),
    )
    assert hidden.status_code == 404, hidden.text
    # The origin (which sees the Patient) is told to use the transfer; no site name is revealed.
    response = await w.env.client.post(
        OTP, headers=w.worker_headers, json=otp_body(w, child["id"], admission_date="2025-03-24")
    )
    assert response.status_code == 409, response.text
    assert error_code(response) == "OTP_TRANSFER_UNRESOLVED"
    assert "Synthetic bf" not in response.text
    await act(w, slip["id"], "not-arrived", {})
    still = await w.env.client.post(
        OTP, headers=w.worker_headers, json=otp_body(w, child["id"], admission_date="2025-03-24")
    )
    assert still.status_code == 409 and error_code(still) == "OTP_TRANSFER_UNRESOLVED"
    await act(
        w,
        slip["id"],
        "cancel",
        {"cancelled_on": "2025-03-29", "cancellation_reason_as_recorded": "Stayed home"},
    )
    # After a cancel the original enrollment is active again, so a second admission is refused
    # by the existing duplicate rule, not by the transfer rule.
    again = await w.env.client.post(
        OTP, headers=w.worker_headers, json=otp_body(w, child["id"], admission_date="2025-03-30")
    )
    assert again.status_code == 409 and error_code(again) != "OTP_TRANSFER_UNRESOLVED"


async def test_admission_detail_and_history_show_transfers_only_with_permission(world):
    w = await sites(world)
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"])).json()
    received = (await receive(w, slip["id"])).json()
    detail = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.worker_headers)).json()
    assert detail["inbound_transfer_id"] is None
    assert detail["transfers_out"] == [
        {
            "id": slip["id"],
            "status": "arrived",
            "transfer_date": "2025-03-20",
            "to_component_code": "outpatient_care",
        }
    ]
    history = (
        await w.env.client.get(
            f"{HISTORY}/{child['id']}/admissions-history", headers=w.worker_headers
        )
    ).json()
    # The origin sees its own admission only; the receiving site's admission stays hidden.
    assert [item["otp_admission_id"] for item in history["items"]] == [admission["id"]]
    item = history["items"][0]
    assert item["transfers_visible"] is True and item["transfer_in"] is None
    assert [t["transfer_id"] for t in item["transfers_out"]] == [slip["id"]]
    dest_history = (
        await w.env.client.get(
            f"{HISTORY}/{child['id']}/admissions-history", headers=w.dest_headers
        )
    ).json()
    assert [i["otp_admission_id"] for i in dest_history["items"]] == [received["admission"]["id"]]
    assert dest_history["items"][0]["transfer_in"]["transfer_id"] == slip["id"]

    # Without transfers.read: no transfer fields in the detail, history flags them hidden.
    await allow_otp(w, user=w.other.id, node="af", permissions=EXIT_ALL, code="no_transfers")
    other_headers = await login(w.env, w.other.email)
    plain = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=other_headers)).json()
    assert "transfers_out" not in plain and "inbound_transfer_id" not in plain
    hidden = (
        await w.env.client.get(f"{HISTORY}/{child['id']}/admissions-history", headers=other_headers)
    ).json()
    origin_item = next(i for i in hidden["items"] if i["otp_admission_id"] == admission["id"])
    assert origin_item["transfers_visible"] is False
    assert origin_item["transfers_out"] == [] and origin_item["transfer_in"] is None


async def test_audit_rows_never_carry_status_reasons_or_free_text(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await create_hiv_and_routine_medicines(w, admission["id"])
    slip = (
        await send(
            w,
            admission["id"],
            to="inpatient_care",
            reason_codes=["anorexia", "other"],
            other_reason_as_recorded="Severe vomiting",
            weight_kg="7.100",
            comments_as_recorded="Family moved",
        )
    ).json()
    await w.env.client.get(f"{TRANSFERS}/{slip['id']}", headers=w.dest_headers)
    await act(w, slip["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    async with w.env.database.session_factory() as db, db.begin():
        rows = list(
            await db.scalars(
                select(AuditEvent).where(AuditEvent.resource_type == "component_transfer")
            )
        )
    assert {row.event_code for row in rows} == {
        "CMAM.TRANSFER_RECORDED",
        "CMAM.TRANSFER_SLIP_VIEWED",
        "CMAM.TRANSFER_OUTCOME_RECORDED",
    }
    for row in rows:
        assert row.category == "cmam"
        assert_safe(row.details)
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentTransferReason)
                .where(ComponentTransferReason.transfer_id == UUID(slip["id"]))
            )
            == 2
        )
