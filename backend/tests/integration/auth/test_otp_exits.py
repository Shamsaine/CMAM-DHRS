"""Stage 15 Part B: OTP exit, CMAM Episode closure and manual close."""

import asyncio
import itertools
import json
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session
from test_locations import login
from test_otp_admissions import OTP, OTP_PERMISSIONS, allow_otp, otp_body
from test_sfp import CREATE_READ as SFP_CREATE_READ
from test_sfp import SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.otp.models import OtpExitRecord

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
EXITS = "/api/v1/otp/exits"
EPISODES = "/api/v1/cmam/episodes"
EXIT_PERMISSIONS = ["otp.exits.read", "otp.exits.create", "otp.exits.correct"]
VISIT_PERMISSIONS = ["otp.visits.read", "otp.visits.create", "otp.visits.correct"]
RECORD_PERMISSIONS = [
    "otp.assessments.read",
    "otp.assessments.create",
    "otp.treatments.read",
    "otp.treatments.create",
]
EXIT_ALL = OTP_PERMISSIONS + VISIT_PERMISSIONS + EXIT_PERMISSIONS + ["patients.read"]
CATEGORIES = {
    "recovered": "Recovered",
    "died": "Death",
    "defaulter": "Defaulter",
    "non_recovered": "Non recovered",
}
AUDIT_KEYS = {
    "otp_exit_record_id",
    "otp_admission_id",
    "patient_id",
    "component_enrollment_id",
    "episode_id",
    "exit_date",
    "episode_closed",
}
# Never in audit metadata: the category (it reveals death), free text, clinical values.
FORBIDDEN_IN_AUDIT = (
    *CATEGORIES,
    *CATEGORIES.values(),
    "Severe pneumonia",
    "Family moved",
    "discharge_rutf_sachets",
    "cause_of_death",
    "default_reason",
    "hiv",
)
FIRST_NAMES = (
    "Adaeze Bisi Chuka Danjuma Efe Funmi Garba Hauwa Ike Jumoke Kelechi Lami Musa Nneka Obi "
    "Patience Rukayat Sani Tobi Uche Victor Wale Yemi Zainab"
).split()
LAST_NAMES = (
    "Okafor Bello Eze Adamu Okon Ajayi Lawal Usman Nwosu Afolabi Yusuf Ibrahim Okeke Udo Etim "
    "Salisu Abubakar Nnamdi Akpan Olatunji Babatunde Danladi Onyeka"
).split()
CHILDREN = itertools.count()


async def new_child(world):
    """A distinct child: a unique date of birth keeps duplicate review out of these tests."""
    index = next(CHILDREN)
    name = f"{FIRST_NAMES[index % len(FIRST_NAMES)]} {LAST_NAMES[index % len(LAST_NAMES)]}"
    dob = (date(2020, 1, 1) + timedelta(days=index)).isoformat()
    return await patient(world, name=name, dob=dob)


async def admitted(world, *, admission_date="2025-03-03", headers=None, **changes):
    child = await new_child(world)
    response = await world.env.client.post(
        OTP,
        headers=headers or world.worker_headers,
        json=otp_body(world, child["id"], admission_date=admission_date, **changes),
    )
    assert response.status_code == 201, response.text
    return child, response.json()


async def record_exit(world, admission_id, *, expected=201, headers=None, **body):
    payload = {"exit_category_code": "recovered", "exit_date": "2025-04-28", **body}
    response = await world.env.client.post(
        f"{OTP}/{admission_id}/exit", headers=headers or world.worker_headers, json=payload
    )
    assert response.status_code == expected, response.text
    return response


def error_code(response):
    return response.json()["error"]["code"]


async def events(world, code, resource_id=None):
    async with world.env.database.session_factory() as db, db.begin():
        query = select(AuditEvent).where(AuditEvent.event_code == code.value)
        if resource_id is not None:
            query = query.where(AuditEvent.resource_id == UUID(str(resource_id)))
        return list(await db.scalars(query.order_by(AuditEvent.occurred_at)))


def assert_safe_audit(details):
    serialized = json.dumps(details, sort_keys=True).lower()
    for value in FORBIDDEN_IN_AUDIT:
        assert value.lower() not in serialized, value


async def lifecycle(world, admission):
    async with world.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        episode = await db.get(CmamEpisode, enrollment.episode_id)
        return enrollment, episode


# Recording ----------------------------------------------------------------------------------


@pytest.mark.parametrize("category", list(CATEGORIES))
async def test_each_table_72_category_ends_enrollment_and_closes_episode(world, category):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    extra = {
        "died": {"cause_of_death_as_recorded": "Severe pneumonia"},
        "defaulter": {"default_reason_as_recorded": "Family moved"},
    }.get(category, {})
    created = (
        await record_exit(
            w,
            admission["id"],
            exit_category_code=category,
            exit_date="2025-04-28",
            discharge_rutf_sachets=14 if category == "recovered" else None,
            referred_to_sfp=category == "recovered",
            **extra,
        )
    ).json()
    assert created["exit_category"] == {"code": category, "label": CATEGORIES[category]}
    assert created["exit_date"] == "2025-04-28"
    assert created["episode_closed_by_exit"] is True
    assert created["hints"] == []
    assert created["recorded_by_user_id"] == str(w.worker.id)
    for field, value in extra.items():
        assert created[field] == value
    assert created["admission"]["id"] == admission["id"]
    assert created["admission"]["component_enrollment"]["status"] == "ended"
    assert created["admission"]["component_enrollment"]["ended_on"] == "2025-04-28"
    assert created["admission"]["episode"] == {
        **admission["episode"],
        "closed_on": "2025-04-28",
        "status": "closed",
    }

    enrollment, episode = await lifecycle(w, admission)
    assert enrollment.ended_on == date(2025, 4, 28) and enrollment.ended_by_user_id == w.worker.id
    assert episode.closed_on == date(2025, 4, 28) and episode.closed_by_user_id == w.worker.id
    recorded = await events(w, EventCode.OTP_EXIT_RECORDED, created["id"])
    assert len(recorded) == 1 and recorded[0].category == "otp"
    assert recorded[0].resource_type == "otp_exit_record"
    assert recorded[0].location_id == UUID(w.nodes["af"]["id"])
    assert set(recorded[0].details) == AUDIT_KEYS
    assert recorded[0].details["episode_closed"] is True
    assert recorded[0].details["exit_date"] == "2025-04-28"
    assert_safe_audit(recorded[0].details)
    assert len(await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED)) == 1
    assert len(await events(w, EventCode.CMAM_EPISODE_CLOSED)) == 1

    read = await w.env.client.get(f"{OTP}/{admission['id']}/exit", headers=w.worker_headers)
    by_id = await w.env.client.get(f"{EXITS}/{created['id']}", headers=w.worker_headers)
    assert read.status_code == by_id.status_code == 200
    assert read.json() == by_id.json() == created
    # The admission detail carries the exit summary for holders of otp.exits.read.
    detail = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.worker_headers)).json()
    assert detail["exit"] == {
        "id": created["id"],
        "exit_category_code": category,
        "exit_category_label": CATEGORIES[category],
        "exit_date": "2025-04-28",
    }


async def test_exit_validation_rejects_without_side_effects(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    _, other = await admitted(w)
    visits = f"{OTP}/{admission['id']}/visits"
    visit = await w.env.client.post(
        visits, headers=w.worker_headers, json={"visit_date": "2025-03-17"}
    )
    foreign = await w.env.client.post(
        f"{OTP}/{other['id']}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
    )
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    cases = [
        ({"exit_category_code": "transferred_to_inpatient"}, 400, "OTP_EXIT_CATEGORY_INVALID"),
        ({"exit_category_code": "refused_inpatient_care"}, 400, "OTP_EXIT_CATEGORY_INVALID"),
        ({"exit_category_code": "cured"}, 400, "OTP_EXIT_CATEGORY_INVALID"),
        ({"exit_category_code": "referral"}, 400, "OTP_EXIT_CATEGORY_INVALID"),
        ({"exit_date": "2025-03-02"}, 400, "OTP_EXIT_DATE_INVALID"),
        ({"exit_date": tomorrow}, 400, "OTP_EXIT_DATE_INVALID"),
        ({"exit_date": "2025-03-16"}, 400, "OTP_EXIT_DATE_INVALID"),
        ({"final_visit_id": foreign.json()["id"]}, 400, "OTP_EXIT_FINAL_VISIT_INVALID"),
        ({"final_visit_id": str(uuid4())}, 400, "OTP_EXIT_FINAL_VISIT_INVALID"),
        ({"cause_of_death_as_recorded": "Severe pneumonia"}, 400, "OTP_EXIT_FIELD_NOT_ALLOWED"),
        (
            {"exit_category_code": "died", "default_reason_as_recorded": "Family moved"},
            400,
            "OTP_EXIT_FIELD_NOT_ALLOWED",
        ),
        (
            {"exit_category_code": "defaulter", "cause_of_death_as_recorded": "x"},
            400,
            "OTP_EXIT_FIELD_NOT_ALLOWED",
        ),
        ({"exit_category_code": ""}, 422, None),
        ({"exit_category_code": None}, 422, None),
        ({"exit_date": None}, 422, None),
        ({"discharge_rutf_sachets": -1}, 422, None),
        ({"discharge_rutf_sachets": "14"}, 422, None),
        ({"referred_to_sfp": "maybe"}, 422, None),
        ({"exit_category_code": "died", "cause_of_death_as_recorded": "   "}, 422, None),
        ({"exit_category_code": "died", "cause_of_death_as_recorded": "x" * 501}, 422, None),
        ({"exit_category_code": "died", "cause_of_death_as_recorded": "a\x00b"}, 422, None),
        ({"episode_closed_by_exit": False}, 422, None),
        ({"recorded_by_user_id": str(uuid4())}, 422, None),
        ({"otp_admission_id": str(uuid4())}, 422, None),
        ({"episode_id": str(uuid4())}, 422, None),
        ({"closed_on": "2025-04-28"}, 422, None),
    ]
    for changes, expected, code in cases:
        response = await record_exit(w, admission["id"], expected=expected, **changes)
        if code:
            assert error_code(response) == code, changes
    missing = await w.env.client.post(
        f"{OTP}/{admission['id']}/exit", headers=w.worker_headers, json={"exit_date": "2025-04-28"}
    )
    assert missing.status_code == 422
    unknown = await record_exit(w, uuid4(), expected=404)
    assert error_code(unknown) == "OTP_ADMISSION_NOT_FOUND"

    enrollment, episode = await lifecycle(w, admission)
    assert enrollment.ended_on is None and episode.closed_on is None
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitRecord)) == 0
    assert await events(w, EventCode.OTP_EXIT_RECORDED) == []
    # The exit date may equal the latest visit date and the admission date.
    created = await record_exit(
        w, admission["id"], exit_date="2025-03-17", final_visit_id=visit.json()["id"]
    )
    assert created.json()["final_visit_id"] == visit.json()["id"]
    _, third = await admitted(w)
    same_day = await record_exit(w, third["id"], exit_date="2025-03-03")
    assert same_day.json()["exit_date"] == "2025-03-03"


async def test_final_visit_outcome_mismatch_is_a_hint_not_a_block(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    results = {}
    for outcome, category in (("died", "recovered"), ("recovered", "recovered"), (None, "died")):
        _, admission = await admitted(w)
        body = {"visit_date": "2025-04-21"}
        if outcome:
            body["visit_outcome_code"] = outcome
        visit = await w.env.client.post(
            f"{OTP}/{admission['id']}/visits", headers=w.worker_headers, json=body
        )
        assert visit.status_code == 201, visit.text
        created = await record_exit(
            w,
            admission["id"],
            exit_category_code=category,
            final_visit_id=visit.json()["id"],
        )
        results[(outcome, category)] = created.json()
    mismatch = results[("died", "recovered")]
    assert [hint["code"] for hint in mismatch["hints"]] == ["FINAL_VISIT_OUTCOME_DIFFERS"]
    assert mismatch["exit_category"]["code"] == "recovered"
    assert results[("recovered", "recovered")]["hints"] == []
    assert results[(None, "died")]["hints"] == []
    # The hint is recomputed on read, and never stored in or sent to the audit trail.
    again = await w.env.client.get(f"{EXITS}/{mismatch['id']}", headers=w.worker_headers)
    assert again.json()["hints"] == mismatch["hints"]
    for audit in await events(w, EventCode.OTP_EXIT_RECORDED):
        assert "hint" not in json.dumps(audit.details).lower()


async def test_other_active_enrollment_keeps_episode_open_and_manual_close(world):
    w = world
    await allow_sfp(
        w,
        permissions=SFP_CREATE_READ + ["sfp.exits.create", "sfp.exits.read"],
        code="sfp_exits",
    )
    await allow_otp(w, permissions=EXIT_ALL + ["cmam.episodes.close"])
    child = await new_child(w)
    sfp = await w.env.client.post(
        SFP, headers=w.worker_headers, json=admission_body(w, child["id"])
    )
    assert sfp.status_code == 201, sfp.text
    otp = await w.env.client.post(OTP, headers=w.worker_headers, json=otp_body(w, child["id"]))
    assert otp.status_code == 201, otp.text
    admission = otp.json()
    episode_id = admission["episode"]["id"]
    assert episode_id == sfp.json()["episode"]["id"]

    created = (await record_exit(w, admission["id"], exit_date="2025-04-14")).json()
    assert created["episode_closed_by_exit"] is False
    assert created["admission"]["component_enrollment"]["status"] == "ended"
    assert created["admission"]["episode"]["status"] == "open"
    assert (await events(w, EventCode.OTP_EXIT_RECORDED))[0].details["episode_closed"] is False
    assert await events(w, EventCode.CMAM_EPISODE_CLOSED) == []

    close = f"{EPISODES}/{episode_id}/close"
    active = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-04-30"}
    )
    assert active.status_code == 409 and error_code(active) == "CMAM_ACTIVE_ENROLLMENTS_REMAIN"

    # The SFP exit (unchanged in Stage 15) ends its enrollment but never closes the Episode.
    sfp_exit = await w.env.client.post(
        f"{SFP}/{sfp.json()['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "referral", "exit_date": "2025-04-21"},
    )
    assert sfp_exit.status_code == 201, sfp_exit.text
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(episode_id))
        assert episode.closed_on is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ComponentEnrollment)
                .where(
                    ComponentEnrollment.episode_id == episode.id,
                    ComponentEnrollment.ended_on.is_(None),
                )
            )
            == 0
        )
    assert await events(w, EventCode.CMAM_EPISODE_CLOSED) == []

    for body, status, code in [
        ({"closed_on": "2025-04-20"}, 400, "CMAM_EPISODE_DATE_INVALID"),
        ({"closed_on": "2025-02-01"}, 400, "CMAM_EPISODE_DATE_INVALID"),
        ({"closed_on": (date.today() + timedelta(days=1)).isoformat()}, 400, None),
        ({}, 422, None),
        ({"closed_on": None}, 422, None),
        ({"closed_on": "2025-04-30", "closed_by_user_id": str(uuid4())}, 422, None),
    ]:
        response = await w.env.client.post(close, headers=w.worker_headers, json=body)
        assert response.status_code == status, (body, response.text)
        if code:
            assert error_code(response) == code
    closed = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-04-21"}
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed" and closed.json()["closed_on"] == "2025-04-21"
    assert closed.json()["closed_by_user_id"] == str(w.worker.id)
    again = await w.env.client.post(
        close, headers=w.worker_headers, json={"closed_on": "2025-04-21"}
    )
    assert again.status_code == 409 and error_code(again) == "CMAM_EPISODE_ALREADY_CLOSED"
    closed_events = await events(w, EventCode.CMAM_EPISODE_CLOSED)
    assert len(closed_events) == 1 and set(closed_events[0].details) == {"patient_id"}

    # The OTP exit did not close this Episode, so correcting its date leaves closed_on alone and
    # cannot move past the closure made by another workflow.
    past_close = await w.env.client.patch(
        f"{EXITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "exit_date": "2025-04-25"},
    )
    assert past_close.status_code == 400 and error_code(past_close) == "OTP_EXIT_DATE_INVALID"
    earlier = await w.env.client.patch(
        f"{EXITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "exit_date": "2025-04-10"},
    )
    assert earlier.status_code == 200, earlier.text
    async with w.env.database.session_factory() as db, db.begin():
        assert (await db.get(CmamEpisode, UUID(episode_id))).closed_on == date(2025, 4, 21)
    assert await events(w, EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED) == []


async def test_manual_close_permission_and_scope(world):
    w = world
    await allow_sfp(
        w,
        permissions=SFP_CREATE_READ + ["sfp.exits.create", "sfp.exits.read"],
        code="sfp_exits",
    )
    child = await new_child(w)
    sfp = (
        await w.env.client.post(SFP, headers=w.worker_headers, json=admission_body(w, child["id"]))
    ).json()
    exited = await w.env.client.post(
        f"{SFP}/{sfp['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "referral", "exit_date": "2025-02-14"},
    )
    assert exited.status_code == 201, exited.text
    close = f"{EPISODES}/{sfp['episode']['id']}/close"
    body = {"closed_on": "2025-02-14"}
    assert (await w.env.client.post(close, json=body)).status_code == 401
    # Without cmam.episodes.close anywhere: 403.
    assert (await w.env.client.post(close, headers=w.worker_headers, json=body)).status_code == 403

    # Held only at another site: the Episode is hidden (404), as is an unknown one.
    await allow_sfp(
        w,
        user=w.other.id,
        node="bf",
        permissions=["patients.read", "cmam.episodes.close"],
        code="closer_bf",
    )
    remote = await login(w.env, w.other.email)
    hidden = await w.env.client.post(close, headers=remote, json=body)
    guessed = await w.env.client.post(f"{EPISODES}/{uuid4()}/close", headers=remote, json=body)
    assert hidden.status_code == guessed.status_code == 404
    assert error_code(hidden) == error_code(guessed) == "CMAM_EPISODE_NOT_FOUND"

    await allow_sfp(
        w,
        user=w.other.id,
        node="af",
        permissions=["patients.read", "cmam.episodes.close"],
        code="closer_af",
    )
    local = await login(w.env, w.other.email)
    closed = await w.env.client.post(close, headers=local, json=body)
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed_by_user_id"] == str(w.other.id)
    # SFP itself still never closes an Episode; only this explicit close did.
    events_closed = await events(w, EventCode.CMAM_EPISODE_CLOSED)
    assert len(events_closed) == 1 and events_closed[0].actor_user_id == w.other.id


async def test_duplicate_and_concurrent_exit(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    await record_exit(w, admission["id"])
    duplicate = await record_exit(w, admission["id"], expected=409)
    assert error_code(duplicate) == "OTP_EXIT_ALREADY_EXISTS"

    _, racing = await admitted(w)

    async def submit():
        return await w.env.client.post(
            f"{OTP}/{racing['id']}/exit",
            headers=w.worker_headers,
            json={"exit_category_code": "defaulter", "exit_date": "2025-04-28"},
        )

    results = await asyncio.gather(submit(), submit())
    assert sorted(response.status_code for response in results) == [201, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert error_code(loser) in {"OTP_EXIT_ALREADY_EXISTS", "OTP_EXIT_ENROLLMENT_ENDED"}
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitRecord)) == 2
    assert len(await events(w, EventCode.OTP_EXIT_RECORDED)) == 2
    assert len(await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED)) == 2
    assert len(await events(w, EventCode.CMAM_EPISODE_CLOSED)) == 2


async def test_exit_requires_active_enrollment(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ComponentEnrollment)
            .where(ComponentEnrollment.id == UUID(admission["component_enrollment"]["id"]))
            .values(ended_on=date(2025, 4, 1), ended_by_user_id=w.worker.id)
        )
    ended = await record_exit(w, admission["id"], expected=409)
    assert error_code(ended) == "OTP_EXIT_ENROLLMENT_ENDED"


async def test_after_exit_new_records_are_refused_but_corrections_continue(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL + RECORD_PERMISSIONS + ["otp.visits.correct"])
    _, admission = await admitted(w)
    url = f"{OTP}/{admission['id']}"
    visit = (
        await w.env.client.post(
            f"{url}/visits", headers=w.worker_headers, json={"visit_date": "2025-03-10"}
        )
    ).json()
    await record_exit(w, admission["id"], exit_date="2025-04-28")
    for path, body, code in [
        ("visits", {"visit_date": "2025-04-28"}, "OTP_VISIT_ENROLLMENT_ENDED"),
        ("assessment", {"cough": True}, "OTP_ASSESSMENT_ENROLLMENT_ENDED"),
        (
            "treatments",
            {"medication_code": "amoxicillin", "given_on": "2025-03-04"},
            "OTP_TREATMENT_ENROLLMENT_ENDED",
        ),
    ]:
        refused = await w.env.client.post(f"{url}/{path}", headers=w.worker_headers, json=body)
        assert refused.status_code == 409 and error_code(refused) == code, path
    corrected_visit = await w.env.client.patch(
        f"/api/v1/otp/visits/{visit['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": visit["updated_at"], "muac_mm": 118},
    )
    assert corrected_visit.status_code == 200, corrected_visit.text
    corrected_admission = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={"expected_updated_at": admission["updated_at"], "age_months": 27},
    )
    assert corrected_admission.status_code == 200, corrected_admission.text
    assert corrected_admission.json()["exit"]["exit_category_code"] == "recovered"
    # No DELETE and no undo.
    for path in (f"{url}/exit", f"{EXITS}/{uuid4()}"):
        assert (await w.env.client.delete(path, headers=w.worker_headers)).status_code == 405


async def test_exit_permissions_scope_and_gated_summary(world):
    w = world
    await allow_otp(w)
    _, admission = await admitted(w)
    url = f"{OTP}/{admission['id']}/exit"
    assert (await w.env.client.post(url, json={})).status_code == 401
    assert (await w.env.client.get(url)).status_code == 401
    assert (await w.env.client.get(f"{EXITS}/{uuid4()}")).status_code == 401
    # Admission permissions grant nothing over exits; the admission detail has no exit key.
    assert (await record_exit(w, admission["id"], expected=403)).status_code == 403
    assert (await w.env.client.get(url, headers=w.worker_headers)).status_code == 403
    plain = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.worker_headers)).json()
    assert "exit" not in plain

    await allow_otp(w, permissions=EXIT_PERMISSIONS + ["patients.read"], code="exits_af")
    missing = await w.env.client.get(url, headers=w.worker_headers)
    assert missing.status_code == 404 and error_code(missing) == "OTP_EXIT_NOT_FOUND"
    gated = (await w.env.client.get(f"{OTP}/{admission['id']}", headers=w.worker_headers)).json()
    assert gated["exit"] is None
    created = (await record_exit(w, admission["id"])).json()

    await allow_otp(w, user=w.other.id, node="bf", permissions=EXIT_ALL, code="exits_bf")
    remote = await login(w.env, w.other.email)
    hidden = await w.env.client.get(f"{EXITS}/{created['id']}", headers=remote)
    guessed = await w.env.client.get(f"{EXITS}/{uuid4()}", headers=remote)
    assert hidden.status_code == guessed.status_code == 404
    assert error_code(hidden) == error_code(guessed) == "OTP_EXIT_NOT_FOUND"
    assert (await w.env.client.get(url, headers=remote)).status_code == 404
    assert (
        await w.env.client.patch(
            f"{EXITS}/{created['id']}",
            headers=remote,
            json={"expected_updated_at": created["updated_at"], "referred_to_sfp": True},
        )
    ).status_code == 404

    await allow_otp(
        w,
        user=w.other.id,
        node="af",
        permissions=["patients.read", "otp.admissions.read", "otp.exits.read"],
        code="exit_reader",
    )
    reader = await login(w.env, w.other.email)
    assert (await w.env.client.get(f"{EXITS}/{created['id']}", headers=reader)).status_code == 200
    forbidden = await w.env.client.patch(
        f"{EXITS}/{created['id']}",
        headers=reader,
        json={"expected_updated_at": created["updated_at"], "referred_to_sfp": True},
    )
    assert forbidden.status_code == 403
    # Their otp.exits.create is held only at bf, so an af admission is outside that scope.
    _, second = await admitted(w)
    outside = await record_exit(w, second["id"], expected=404, headers=reader)
    assert error_code(outside) == "OTP_ADMISSION_NOT_FOUND"


# Correction ---------------------------------------------------------------------------------


async def test_exit_correction_revalidates_and_moves_lifecycle_dates(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    created = (
        await record_exit(
            w,
            admission["id"],
            exit_category_code="died",
            cause_of_death_as_recorded="Severe pneumonia",
            exit_date="2025-04-28",
        )
    ).json()
    url = f"{EXITS}/{created['id']}"

    async def patch(body, expected=200):
        response = await w.env.client.patch(url, headers=w.worker_headers, json=body)
        assert response.status_code == expected, (body, response.text)
        return response

    token = created["updated_at"]
    keeps_cause = await patch(
        {"expected_updated_at": token, "exit_category_code": "recovered"}, 400
    )
    assert error_code(keeps_cause) == "OTP_EXIT_FIELD_NOT_ALLOWED"
    for invalid in (
        {},
        {"exit_category_code": None},
        {"exit_date": None},
        {"otp_admission_id": str(uuid4())},
        {"episode_closed_by_exit": False},
    ):
        await patch({"expected_updated_at": token, **invalid}, 422)
    await patch({"exit_date": "2025-04-01"}, 422)
    await patch({"expected_updated_at": "2025-04-28T10:00:00", "exit_date": "2025-04-01"}, 422)
    for bad in ("2025-03-01", (date.today() + timedelta(days=1)).isoformat()):
        response = await patch({"expected_updated_at": token, "exit_date": bad}, 400)
        assert error_code(response) == "OTP_EXIT_DATE_INVALID"
    invalid_category = await patch(
        {"expected_updated_at": token, "exit_category_code": "absent"}, 400
    )
    assert error_code(invalid_category) == "OTP_EXIT_CATEGORY_INVALID"

    corrected = (
        await patch(
            {
                "expected_updated_at": token,
                "exit_category_code": "recovered",
                "cause_of_death_as_recorded": None,
                "exit_date": "2025-04-21",
                "discharge_rutf_sachets": 14,
            }
        )
    ).json()
    assert corrected["exit_category"] == {"code": "recovered", "label": "Recovered"}
    assert corrected["cause_of_death_as_recorded"] is None
    assert corrected["exit_date"] == "2025-04-21" and corrected["discharge_rutf_sachets"] == 14
    assert corrected["admission"]["component_enrollment"]["ended_on"] == "2025-04-21"
    assert corrected["admission"]["episode"]["closed_on"] == "2025-04-21"
    assert corrected["updated_at"] != token
    enrollment, episode = await lifecycle(w, admission)
    assert enrollment.ended_on == episode.closed_on == date(2025, 4, 21)

    stale = await patch({"expected_updated_at": token, "referred_to_sfp": True}, 409)
    assert error_code(stale) == "OTP_EXIT_VERSION_CONFLICT"
    unchanged = await patch(
        {"expected_updated_at": corrected["updated_at"], "exit_date": "2025-04-21"}
    )
    assert unchanged.json()["updated_at"] == corrected["updated_at"]

    audit = await events(w, EventCode.OTP_EXIT_CORRECTED, created["id"])
    assert len(audit) == 1
    assert audit[0].details["changed_fields"] == [
        "cause_of_death_as_recorded",
        "discharge_rutf_sachets",
        "exit_category_code",
        "exit_date",
    ]
    assert set(audit[0].details) == AUDIT_KEYS | {"changed_fields"}
    assert_safe_audit({k: v for k, v in audit[0].details.items() if k != "changed_fields"})
    assert "recovered" not in json.dumps(audit[0].details)
    date_events = await events(w, EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED)
    assert len(date_events) == 1
    assert date_events[0].details == {
        "patient_id": admission["patient"]["id"],
        "changed_fields": ["closed_on"],
    }
    assert len(await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED)) == 1


# Rollback -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "failure",
    ["exit_audit", "episode_audit", "persistence"],
)
async def test_exit_failure_rolls_back_enrollment_and_episode(world, monkeypatch, request, failure):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    if failure == "persistence":

        def fail_flush(session, _flush_context, _instances):
            if any(isinstance(instance, OtpExitRecord) for instance in session.new):
                raise RuntimeError("synthetic OTP exit persistence failure")

        event.listen(Session, "before_flush", fail_flush)
        request.addfinalizer(lambda: event.remove(Session, "before_flush", fail_flush))
    else:
        target = (
            EventCode.OTP_EXIT_RECORDED
            if failure == "exit_audit"
            else EventCode.CMAM_EPISODE_CLOSED
        )
        original = AuditService.record_event

        async def fail_event(self, code, **kwargs):
            if code == target:
                raise RuntimeError("synthetic Stage 15 audit failure")
            return await original(self, code, **kwargs)

        monkeypatch.setattr(AuditService, "record_event", fail_event)
    response = await w.env.client.post(
        f"{OTP}/{admission['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "recovered", "exit_date": "2025-04-28"},
    )
    assert response.status_code == 500
    enrollment, episode = await lifecycle(w, admission)
    assert enrollment.ended_on is None and episode.closed_on is None
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(OtpExitRecord)) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event_code.in_(
                        [
                            EventCode.OTP_EXIT_RECORDED.value,
                            EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED.value,
                            EventCode.CMAM_EPISODE_CLOSED.value,
                        ]
                    )
                )
            )
            == 0
        )


@pytest.mark.parametrize(
    "failing",
    [EventCode.OTP_EXIT_CORRECTED, EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED],
)
async def test_exit_correction_failure_rolls_back(world, monkeypatch, failing):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    _, admission = await admitted(w)
    created = (await record_exit(w, admission["id"], exit_date="2025-04-28")).json()
    original = AuditService.record_event

    async def fail_event(self, code, **kwargs):
        if code == failing:
            raise RuntimeError("synthetic Stage 15 correction audit failure")
        return await original(self, code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    response = await w.env.client.patch(
        f"{EXITS}/{created['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": created["updated_at"], "exit_date": "2025-04-14"},
    )
    assert response.status_code == 500
    enrollment, episode = await lifecycle(w, admission)
    assert enrollment.ended_on == episode.closed_on == date(2025, 4, 28)
    async with w.env.database.session_factory() as db, db.begin():
        record = await db.get(OtpExitRecord, UUID(created["id"]))
        assert record.exit_date == date(2025, 4, 28)
        assert record.updated_at.isoformat().startswith(created["updated_at"][:19])
    assert await events(w, EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED) == []


async def test_manual_close_failure_rolls_back(world, monkeypatch):
    w = world
    await allow_sfp(
        w,
        permissions=SFP_CREATE_READ + ["sfp.exits.create", "sfp.exits.read", "cmam.episodes.close"],
        code="sfp_closer",
    )
    child = await new_child(w)
    sfp = (
        await w.env.client.post(SFP, headers=w.worker_headers, json=admission_body(w, child["id"]))
    ).json()
    await w.env.client.post(
        f"{SFP}/{sfp['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "referral", "exit_date": "2025-02-14"},
    )
    original = AuditService.record_event

    async def fail_event(self, code, **kwargs):
        if code == EventCode.CMAM_EPISODE_CLOSED:
            raise RuntimeError("synthetic manual close audit failure")
        return await original(self, code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    response = await w.env.client.post(
        f"{EPISODES}/{sfp['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-02-14"},
    )
    assert response.status_code == 500
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(sfp["episode"]["id"]))
        assert episode.closed_on is None and episode.closed_by_user_id is None
