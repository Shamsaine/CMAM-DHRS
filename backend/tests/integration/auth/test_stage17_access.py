"""Stage 17 G: 401/403/404 on every new route, audit atomicity for every mutation, audit scan,
guidance, and a static check that no follow-up threshold is applied by the code."""

import ast
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from test_locations import login
from test_otp_admissions import OTP, allow_otp
from test_otp_attendance import ALL, FOLLOW_UP, absence
from test_otp_defaulters import DEFAULTERS, defaulted, report, report_url
from test_otp_exits import EPISODES, admitted
from test_otp_home_visits import HOME_VISITS, RESULT, request
from test_transfer_outcomes import fail_on
from test_transfers import TRANSFERS, act, send, sites

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ComponentTransfer
from cmam_dhrs.modules.otp.models import (
    OtpExitFollowUpReport,
    OtpExitRecord,
    OtpFollowUpVisit,
    OtpHomeVisit,
    OtpHomeVisitAbsenceReason,
    OtpHomeVisitReason,
)

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
GUIDANCE = "/api/v1/otp/guidance/follow-up"
FOLLOW_UP_KEYS = [
    "otp.absence.home_visit_after_consecutive",
    "otp.defaulter.consecutive_absences",
    "otp.home_visit.criteria",
    "otp.missing_patient.transfer_days",
    "otp.returned_defaulter.window_months",
]
STAGE17_EVENTS = [
    EventCode.OTP_HOME_VISIT_RECORDED,
    EventCode.OTP_HOME_VISIT_UPDATED,
    EventCode.OTP_HOME_VISIT_CORRECTED,
    EventCode.OTP_EXIT_FOLLOW_UP_RECORDED,
    EventCode.OTP_EXIT_FOLLOW_UP_CORRECTED,
    EventCode.OTP_EXIT_FOLLOW_UP_WITHDRAWN,
]
SOURCE = Path("src/cmam_dhrs/modules/otp")
FOLLOW_UP_MODULES = ("attendance.py", "home_visits.py", "defaulters.py")


async def test_401_403_404_on_every_new_route(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission, record = await defaulted(w)
    _, active = await admitted(w)
    visit = (await request(w, active["id"])).json()
    death = (await report(w, record["id"])).json()["death_report"]
    routes = [
        ("POST", f"{OTP}/{active['id']}/absences", {"absence_date": "2025-03-10"}),
        ("GET", f"{OTP}/{active['id']}/attendance", None),
        ("GET", FOLLOW_UP, None),
        (
            "POST",
            f"{OTP}/{active['id']}/home-visits",
            {"requested_on": "2025-03-25", "reason_codes": ["absenteeism"]},
        ),
        ("GET", f"{OTP}/{active['id']}/home-visits", None),
        ("GET", HOME_VISITS, None),
        ("GET", f"{HOME_VISITS}/{visit['id']}", None),
        ("POST", f"{HOME_VISITS}/{visit['id']}/result", RESULT),
        (
            "POST",
            f"{HOME_VISITS}/{visit['id']}/cancel",
            {"cancelled_on": "2025-03-26", "cancellation_reason_as_recorded": "x"},
        ),
        (
            "PATCH",
            f"{HOME_VISITS}/{visit['id']}",
            {"expected_updated_at": visit["updated_at"], "request_note_as_recorded": "x"},
        ),
        ("GET", DEFAULTERS, None),
        ("POST", report_url(record["id"]), {"learned_on": "2025-04-02"}),
        (
            "PATCH",
            report_url(record["id"]),
            {"expected_updated_at": death["updated_at"], "died_on": "2025-03-27"},
        ),
        (
            "POST",
            report_url(record["id"], "/withdraw"),
            {
                "expected_updated_at": death["updated_at"],
                "withdrawn_on": "2025-04-03",
                "withdrawal_reason_as_recorded": "x",
            },
        ),
        ("GET", GUIDANCE, None),
    ]
    plain = await account_factory("plain17@example.com")
    await allow_otp(
        w, user=plain.id, permissions=["patients.read", "otp.admissions.read"], code="p17"
    )
    plain_headers = await login(w.env, plain.email)
    remote = await account_factory("remote_all17@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="r17")
    remote_headers = await login(w.env, remote.email)
    lists = {FOLLOW_UP, HOME_VISITS, DEFAULTERS, GUIDANCE}
    for method, path, body in routes:
        kwargs = {"json": body} if body is not None else {}
        anonymous = await w.env.client.request(method, path, **kwargs)
        assert anonymous.status_code == 401, (method, path)
        forbidden = await w.env.client.request(method, path, headers=plain_headers, **kwargs)
        assert forbidden.status_code == 403, (method, path, forbidden.text)
        if path in lists:
            continue
        hidden = await w.env.client.request(method, path, headers=remote_headers, **kwargs)
        assert hidden.status_code == 404, (method, path, hidden.text)
        missing = (
            path.replace(visit["id"], str(uuid4()))
            .replace(active["id"], str(uuid4()))
            .replace(record["id"], str(uuid4()))
        )
        unknown = await w.env.client.request(method, missing, headers=w.worker_headers, **kwargs)
        assert unknown.status_code == 404, (method, missing, unknown.text)
    async with w.env.database.session_factory() as db, db.begin():
        stored = await db.get(OtpHomeVisit, visit["id"])
        assert stored.status == "requested"


async def test_home_visit_permissions_are_separate(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission = await admitted(w)
    visit = (await request(w, admission["id"])).json()
    reader = await account_factory("hv_reader@example.com")
    await allow_otp(
        w,
        user=reader.id,
        permissions=["patients.read", "otp.admissions.read", "otp.home_visits.read"],
        code="hvr",
    )
    headers = await login(w.env, reader.email)
    assert (
        await w.env.client.get(f"{HOME_VISITS}/{visit['id']}", headers=headers)
    ).status_code == 200
    denied = await w.env.client.post(
        f"{HOME_VISITS}/{visit['id']}/result", headers=headers, json=RESULT
    )
    assert denied.status_code == 403
    creator = await account_factory("hv_creator@example.com")
    await allow_otp(
        w,
        user=creator.id,
        permissions=[
            "patients.read",
            "otp.admissions.read",
            "otp.home_visits.read",
            "otp.home_visits.create",
        ],
        code="hvc",
    )
    creator_headers = await login(w.env, creator.email)
    no_correct = await w.env.client.patch(
        f"{HOME_VISITS}/{visit['id']}",
        headers=creator_headers,
        json={"expected_updated_at": visit["updated_at"], "request_note_as_recorded": "x"},
    )
    assert no_correct.status_code == 403
    done = await w.env.client.post(
        f"{HOME_VISITS}/{visit['id']}/result", headers=creator_headers, json=RESULT
    )
    assert done.status_code == 200, done.text


# Audit atomicity -----------------------------------------------------------------------------


async def snapshot(w):
    async with w.env.database.session_factory() as db, db.begin():

        def count(model):
            return select(func.count()).select_from(model)

        counts = [
            await db.scalar(count(model))
            for model in (
                OtpFollowUpVisit,
                OtpHomeVisit,
                OtpHomeVisitReason,
                OtpHomeVisitAbsenceReason,
                OtpExitFollowUpReport,
                OtpExitRecord,
                AuditEvent,
            )
        ]
        visits = [
            (row.id, row.status, row.child_status, row.updated_at, row.request_note_as_recorded)
            for row in await db.scalars(select(OtpHomeVisit).order_by(OtpHomeVisit.id))
        ]
        reports = [
            (row.id, row.died_on, row.withdrawn_on, row.updated_at)
            for row in await db.scalars(select(OtpExitFollowUpReport))
        ]
        exits = [
            (row.id, row.exit_date, row.defaulter_confirmed_on, row.updated_at)
            for row in await db.scalars(select(OtpExitRecord))
        ]
        transfers = [
            (row.id, row.status, row.outcome_date, row.death_recorded_after_closure)
            for row in await db.scalars(select(ComponentTransfer))
        ]
        enrollments = [
            (row.id, row.ended_on) for row in await db.scalars(select(ComponentEnrollment))
        ]
        episodes = [(row.id, row.closed_on) for row in await db.scalars(select(CmamEpisode))]
    return counts, visits, reports, exits, transfers, enrollments, episodes


async def prepared(w, kind):
    """The state just before the mutation; returns (method, path, body)."""
    if kind in {"death_after_close", "correct_death_after_close"}:
        _, admission = await admitted(w)
        slip = (await send(w, admission["id"], to="inpatient_care")).json()
        await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
        closed = await w.env.client.post(
            f"{EPISODES}/{admission['episode']['id']}/close",
            headers=w.worker_headers,
            json={"closed_on": "2025-03-27"},
        )
        assert closed.status_code == 200
        if kind == "death_after_close":
            return "POST", f"{TRANSFERS}/{slip['id']}/death-in-transit", {"died_on": "2025-03-30"}
        died = (await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-30"})).json()
        return (
            "PATCH",
            f"{TRANSFERS}/{slip['id']}",
            {"expected_updated_at": died["updated_at"], "died_on": "2025-04-02"},
        )
    if kind == "absence":
        _, admission = await admitted(w)
        return "POST", f"{OTP}/{admission['id']}/absences", {"absence_date": "2025-03-10"}
    if kind in {"request", "result", "cancel", "correct_visit"}:
        _, admission = await admitted(w)
        if kind == "request":
            return (
                "POST",
                f"{OTP}/{admission['id']}/home-visits",
                {
                    "requested_on": "2025-03-25",
                    "reason_codes": ["absenteeism"],
                    **RESULT,
                    "absence_reason_codes": ["migration"],
                },
            )
        visit = (await request(w, admission["id"])).json()
        if kind == "result":
            return (
                "POST",
                f"{HOME_VISITS}/{visit['id']}/result",
                {
                    **RESULT,
                    "absence_reason_codes": ["distance"],
                },
            )
        if kind == "cancel":
            return (
                "POST",
                f"{HOME_VISITS}/{visit['id']}/cancel",
                {
                    "cancelled_on": "2025-03-26",
                    "cancellation_reason_as_recorded": "Came back",
                },
            )
        return (
            "PATCH",
            f"{HOME_VISITS}/{visit['id']}",
            {
                "expected_updated_at": visit["updated_at"],
                "reason_codes": ["defaulting"],
                "request_note_as_recorded": "Changed",
            },
        )
    if kind == "confirmed_exit":
        _, admission = await admitted(w)
        return (
            "POST",
            f"{OTP}/{admission['id']}/exit",
            {
                "exit_category_code": "defaulter",
                "exit_date": "2025-03-24",
                "defaulter_confirmed_on": "2025-03-24",
            },
        )
    _, _, record = await defaulted(w)
    if kind == "report":
        return (
            "POST",
            report_url(record["id"]),
            {"learned_on": "2025-04-02", "died_on": "2025-03-27"},
        )
    death = (await report(w, record["id"])).json()["death_report"]
    if kind == "correct_report":
        return (
            "PATCH",
            report_url(record["id"]),
            {
                "expected_updated_at": death["updated_at"],
                "died_on": "2025-03-27",
            },
        )
    if kind == "withdraw":
        return (
            "POST",
            report_url(record["id"], "/withdraw"),
            {
                "expected_updated_at": death["updated_at"],
                "withdrawn_on": "2025-04-03",
                "withdrawal_reason_as_recorded": "Wrong child",
            },
        )
    raise AssertionError(kind)


@pytest.mark.parametrize(
    ("kind", "failing"),
    [
        ("absence", EventCode.OTP_VISIT_CREATED),
        ("request", EventCode.OTP_HOME_VISIT_RECORDED),
        ("result", EventCode.OTP_HOME_VISIT_UPDATED),
        ("cancel", EventCode.OTP_HOME_VISIT_UPDATED),
        ("correct_visit", EventCode.OTP_HOME_VISIT_CORRECTED),
        ("confirmed_exit", EventCode.OTP_EXIT_RECORDED),
        ("report", EventCode.OTP_EXIT_FOLLOW_UP_RECORDED),
        ("correct_report", EventCode.OTP_EXIT_FOLLOW_UP_CORRECTED),
        ("withdraw", EventCode.OTP_EXIT_FOLLOW_UP_WITHDRAWN),
        ("death_after_close", EventCode.CMAM_TRANSFER_OUTCOME_RECORDED),
        ("death_after_close", EventCode.OTP_EXIT_RECORDED),
        ("death_after_close", EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED),
        ("death_after_close", EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED),
        ("correct_death_after_close", EventCode.CMAM_TRANSFER_CORRECTED),
        ("correct_death_after_close", EventCode.OTP_EXIT_CORRECTED),
        ("correct_death_after_close", EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED),
    ],
)
async def test_audit_failure_rolls_back_every_mutation(world, monkeypatch, kind, failing):
    w = await sites(
        world,
        origin=ALL
        + ["transfers.create", "transfers.read", "transfers.record_outcome", "transfers.correct"],
    )
    method, path, body = await prepared(w, kind)
    before = await snapshot(w)
    fail_on(monkeypatch, failing)
    response = await w.env.client.request(method, path, headers=w.worker_headers, json=body)
    assert response.status_code == 500, response.text
    assert await snapshot(w) == before


# Audit scan ----------------------------------------------------------------------------------


async def test_no_stage17_audit_row_reveals_a_death_or_free_text(world):
    w = world
    await allow_otp(w, permissions=ALL)
    _, admission, record = await defaulted(w)
    visit = (
        await request(
            w,
            admission["id"],
            **{**RESULT, "child_status": "died", "findings_as_recorded": "Buried on Friday"},
            absence_reason_codes=["death_of_child"],
            request_note_as_recorded="Neighbour said",
        )
    ).json()
    death = (
        await report(
            w,
            record["id"],
            died_on="2025-03-27",
            cause_of_death_as_recorded="Measles",
            otp_home_visit_id=visit["id"],
        )
    ).json()["death_report"]
    await w.env.client.patch(
        report_url(record["id"]),
        headers=w.worker_headers,
        json={"expected_updated_at": death["updated_at"], "cause_of_death_as_recorded": "Cholera"},
    )
    async with w.env.database.session_factory() as db, db.begin():
        rows = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code.in_([code.value for code in STAGE17_EVENTS])
                )
            )
        )
    assert {row.event_code for row in rows} == {
        "OTP.HOME_VISIT_RECORDED",
        "OTP.EXIT_FOLLOW_UP_RECORDED",
        "OTP.EXIT_FOLLOW_UP_CORRECTED",
    }
    for row in rows:
        text = f"{row.event_code} {row.resource_type} {row.details}".lower()
        for value in (
            "died",
            "death",
            "dead",
            "buried",
            "friday",
            "neighbour",
            "measles",
            "cholera",
            "2025-03-27",
            "alive",
            "completed",
            "requested",
            "+234",
            "hiv",
        ):
            assert value not in text, (row.event_code, value)
        assert row.category == "otp"


# Guidance ------------------------------------------------------------------------------------


async def test_follow_up_guidance_lists_keys_verbatim_and_needs_visits_read(world):
    w = world
    assert (await w.env.client.get(GUIDANCE)).status_code == 401
    await allow_otp(w, permissions=["patients.read", "otp.admissions.read"], code="no_vis")
    assert (await w.env.client.get(GUIDANCE, headers=w.worker_headers)).status_code == 403
    await allow_otp(w, permissions=["patients.read", "otp.visits.read"], code="vis_read")
    response = await w.env.client.get(GUIDANCE, headers=w.worker_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topic"] == "follow-up" and body["component_code"] == "outpatient_care"
    assert "not applied to this child" in body["note"]
    assert "request a home visit" in body["note"]
    assert [value["rule_key"] for value in body["values"]] == FOLLOW_UP_KEYS
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_code.like("CLINICAL%"))
            )
            == 0
        )


# Static checks -------------------------------------------------------------------------------


def test_follow_up_code_applies_no_threshold_and_reads_no_rule():
    """No 2, 3, 7, 14 or 21 and no 2-month window in the follow-up modules (P21)."""
    thresholds = {2, 3, 7, 14, 21, 60, 61}
    for name in FOLLOW_UP_MODULES:
        tree = ast.parse((SOURCE / name).read_text(encoding="utf-8"))
        numbers = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
        }
        assert not numbers & thresholds, (name, numbers & thresholds)
        source = (SOURCE / name).read_text(encoding="utf-8")
        for forbidden in ("clinical_rules", "timedelta", "relativedelta", "window_months"):
            assert forbidden not in source, (name, forbidden)
    # Home visits are never created from a visit outcome or by the visit service.
    for name in ("visits.py", "exits.py", "service.py"):
        assert "OtpHomeVisit(" not in (SOURCE / name).read_text(encoding="utf-8"), name
    assert "OtpHomeVisit(" not in Path("src/cmam_dhrs/modules/transfers/service.py").read_text(
        encoding="utf-8"
    )


def test_sfp_and_patient_predicate_untouched_by_stage17():
    sfp = Path("src/cmam_dhrs/modules/sfp")
    for path in sfp.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for name in ("home_visit", "defaulter_confirmed_on", "death_recorded_after_closure"):
            assert name not in text, (path, name)
    access = Path("src/cmam_dhrs/modules/patients/access.py").read_text(encoding="utf-8")
    assert "home_visit" not in access


async def test_follow_up_list_excludes_transferred_children_whatever_the_status(world):
    w = await sites(
        world, origin=ALL + ["transfers.create", "transfers.read", "transfers.record_outcome"]
    )
    _, pending = await admitted(w)
    await send(w, pending["id"])
    _, missing = await admitted(w)
    slip = (await send(w, missing["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
    _, staying = await admitted(w)
    page = (await w.env.client.get(FOLLOW_UP, headers=w.worker_headers)).json()
    assert [item["otp_admission_id"] for item in page["items"]] == [staying["id"]]
    # Missing patients remain visible through the transfer list, not here.
    transfers = (
        await w.env.client.get(
            TRANSFERS, headers=w.worker_headers, params={"status": "not_arrived"}
        )
    ).json()
    assert [item["id"] for item in transfers["items"]] == [slip["id"]]
    # The destination OTP lists the received child only once received.
    await absence(w, staying["id"], "2025-03-10")
    assert (await w.env.client.get(FOLLOW_UP, headers=w.dest_headers)).json()["total"] == 0
