"""Stage 20: the monthly CMAM report, its trend and the children behind a number.

The worked example of the Stage 20 brief (Section 7) is built through the API, not by inserting
rows. Site 1 (af) and Site 2 (afw) are two facilities of State a, LGA a1. All children are
admitted at Site 1 on 3 March 2025 as new cases aged 26 months, unless stated. Invented data.
"""

import time
from contextlib import contextmanager
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from sqlalchemy import event, func, select, text
from test_locations import login
from test_otp_admissions import OTP, allow_otp, load_migration, otp_body
from test_otp_exits import EXITS, new_child
from test_sfp import SFP
from test_sfp import admission_body as sfp_admission_body

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.audit.models import AuditEvent

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
REPORTS = "/api/v1/reports/otp"
TRANSFERS = "/api/v1/transfers"
COLUMNS = ("a", "b1", "b2", "c", "not_classified", "d", "e1", "e2", "e3", "e4", "f", "g", "h")
# Site rows run on the Stage 18 backend; the State row is their sum (brief, Section 7).
EXPECTED = {
    ("af", "2025-03"): (0, 8, 1, 0, 1, 10, 0, 0, 0, 1, 2, 3, 7),
    ("af", "2025-04"): (7, 0, 0, 1, 0, 1, 1, 1, 1, 0, 0, 3, 5),
    ("afw", "2025-04"): (0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1),
    ("a", "2025-04"): (7, 0, 0, 2, 0, 2, 1, 1, 1, 0, 0, 3, 6),
}
LIST_LINE = {
    "a": "a",
    "b1": "b1",
    "b2": "b2",
    "c": "c",
    "not_classified": "nc",
    "d": "d",
    "e1": "e1",
    "e2": "e2",
    "e3": "e3",
    "e4": "e4",
    "f": "f",
    "g": "g",
    "h": "h",
}


async def post(w, path, body, expected=201):
    response = await w.env.client.post(path, headers=w.headers, json=body)
    assert response.status_code == expected, response.text
    return response.json()


async def get(w, path, headers=None, expected=200, **params):
    params = {key: value for key, value in params.items() if value is not None}
    response = await w.env.client.get(path, headers=headers or w.headers, params=params)
    assert response.status_code == expected, response.text
    return response.json()


async def admit(w, *, patient_id=None, **changes):
    if patient_id is None:
        patient_id = (await new_child(w))["id"]
    return await post(w, OTP, otp_body(w, patient_id, **changes))


async def exit_(w, admission, category, exit_date):
    return await post(
        w,
        f"{OTP}/{admission['id']}/exit",
        {"exit_category_code": category, "exit_date": exit_date},
    )


async def send(w, admission, *, to, transfer_date, dest=None):
    body = {"to_component_code": to, "transfer_date": transfer_date}
    if dest is not None:
        body["destination_location_id"] = w.nodes[dest]["id"]
    else:
        body["destination_name_as_recorded"] = "Invented Stabilisation Centre"
    if to == "inpatient_care":
        body["reason_codes"] = ["anorexia"]
    else:
        body["other_reason_as_recorded"] = "Family moved"
    return await post(w, f"{OTP}/{admission['id']}/transfers", body)


async def act(w, transfer, action, body, expected=200):
    return await post(w, f"{TRANSFERS}/{transfer['id']}/{action}", body, expected)


async def monthly(w, node, month, headers=None, expected=200):
    params = {"month": month}
    if node is not None:
        params["location_id"] = w.nodes[node]["id"]
    return await get(w, f"{REPORTS}/monthly", headers=headers, expected=expected, **params)


def row(totals):
    return tuple(totals[column] for column in COLUMNS)


async def audit_count(w):
    async with w.env.database.session_factory() as db, db.begin():
        return await db.scalar(select(func.count()).select_from(AuditEvent))


async def worked_example(w):
    """Children 1-11 of the brief, in the order of the dates. Returns admissions by number
    and the transfer of child 2 (its death is recorded by the caller)."""
    child = {}
    patients = {}
    for number in range(1, 11):
        changes = {}
        if number == 8:
            changes = {"entry_category_code": None, "entry_subtype_code": None, "age_months": None}
        elif number == 9:
            changes = {"age_months": 62}
        patients[number] = (await new_child(w))["id"]
        child[number] = await admit(w, patient_id=patients[number], **changes)
    await exit_(w, child[10], "non_recovered", "2025-03-03")
    await send(w, child[4], to="inpatient_care", transfer_date="2025-03-20")
    cancelled = await send(w, child[5], to="inpatient_care", transfer_date="2025-03-20")
    await act(
        w,
        cancelled,
        "cancel",
        {"cancelled_on": "2025-03-20", "cancellation_reason_as_recorded": "Entered in error"},
    )
    await post(
        w,
        f"{OTP}/{child[6]['id']}/transfer-refusals",
        {"transfer_date": "2025-03-20", "reason_codes": ["anorexia"]},
    )
    to_sc = await send(w, child[2], to="inpatient_care", transfer_date="2025-03-28")
    to_site_2 = await send(
        w, child[3], to="outpatient_care", transfer_date="2025-03-31", dest="afw"
    )
    await act(w, to_site_2, "otp-admission", {"admission_date": "2025-04-02"}, expected=201)
    await exit_(w, child[7], "defaulter", "2025-04-10")
    child[11] = await admit(
        w,
        patient_id=patients[7],
        admission_date="2025-04-20",
        entry_category_code="old_case",
        entry_subtype_code="returned_defaulter",
        previous_otp_admission_id=child[7]["id"],
    )
    await exit_(w, child[1], "recovered", "2025-04-28")
    return child, to_sc


async def test_worked_example_report_trend_and_children(world, subtests):
    w = world
    child, to_sc = await worked_example(w)
    before_audit = await audit_count(w)

    with subtests.test("before the death of child 2 is recorded"):
        march = await monthly(w, "af", "2025-03")
        assert (march["totals"]["f"], march["totals"]["g"], march["totals"]["h"]) == (3, 4, 6)
        april = await monthly(w, "af", "2025-04")
        assert april["totals"]["a"] == 6

    await act(w, to_sc, "death-in-transit", {"died_on": "2025-04-02"})
    before_audit = await audit_count(w)

    reports = {}
    with subtests.test("report"):
        for (node, month), expected in EXPECTED.items():
            report = await monthly(w, node, month)
            reports[(node, month)] = report
            assert row(report["totals"]) == expected, (node, month)
            totals = report["totals"]
            assert totals["a"] + totals["d"] - totals["g"] == totals["h"]
            assert totals["unexplained_exits"] == 0
            # The totals are the sum of the rows.
            for column in COLUMNS:
                assert sum(r["totals"][column] for r in report["rows"]) == totals[column]
        assert (
            reports[("af", "2025-03")]["totals"]["h"] == reports[("af", "2025-04")]["totals"]["a"]
        )
        march = reports[("af", "2025-03")]["totals"]
        assert (march["f_inpatient"], march["f_outpatient"]) == (1, 1)
        rates = reports[("af", "2025-04")]["totals"]["rates"]
        for name in ("recovered", "died", "defaulter"):
            assert (rates[name]["count"], rates[name]["denominator"]) == (1, 3)
            assert rates[name]["percentage"] == "33.3"
            assert rates[name]["result"] == "not_met"
        assert rates["recovered"]["target"]["operator"] == ">"
        assert rates["recovered"]["target"]["value"] == "75"
        assert (rates["non_recovered"]["percentage"], rates["non_recovered"]["count"]) == ("0.0", 0)
        assert rates["non_recovered"]["target"] is None
        assert rates["non_recovered"]["result"] is None
        assert reports[("afw", "2025-04")]["totals"]["rates"] is None
        state = reports[("a", "2025-04")]
        assert state["row_level"] == "lga"
        assert [r["place"]["id"] for r in state["rows"]] == [w.nodes["a1"]["id"]]
        site = reports[("af", "2025-04")]
        assert site["place"]["place"]["id"] == w.nodes["af"]["id"]
        assert site["place"]["lga"]["id"] == w.nodes["a1"]["id"]
        assert site["place"]["state"]["id"] == w.nodes["a"]["id"]
        assert site["row_level"] == "site" and site["month_complete"] is True
        assert site["first_day"] == "2025-04-01" and site["last_day"] == "2025-04-30"
        assert site["sending_date"] == {"level": "facility_to_lga", "day": 5, "date": "2025-05-05"}
        assert state["sending_date"]["level"] == "state_to_federal"
        assert site["new_cases_by_sex"]["total"] == 0
        assert reports[("af", "2025-03")]["new_cases_by_sex"]["total"] == 9
        assert "hiv" in site  # the administrator holds otp.hiv_status.read
        assert "hiv_totals" not in site["not_included"]

    with subtests.test("trend"):
        trend = await get(
            w, f"{REPORTS}/trend", month="2025-04", months=2, location_id=w.nodes["af"]["id"]
        )
        assert [m["month"] for m in trend["months"]] == ["2025-03", "2025-04"]
        for entry, key in zip(trend["months"], ("2025-03", "2025-04"), strict=True):
            expected = dict(zip(COLUMNS, EXPECTED[("af", key)], strict=True))
            assert entry["a"] == expected["a"] and entry["h"] == expected["h"]
            assert entry["new_cases"] == expected["b1"] + expected["b2"]
            assert entry["old_cases"] == expected["c"]
            assert entry["not_classified"] == expected["not_classified"]
            for column in ("d", "e1", "e2", "e3", "e4", "f", "g"):
                assert entry[column] == expected[column]
        assert trend["months"][1]["rates"]["recovered"]["percentage"] == "33.3"
        assert "hiv" not in str(trend).lower()
        assert trend["new_cases"]["total"] == 0
        march_trend = await get(
            w, f"{REPORTS}/trend", month="2025-03", months=1, location_id=w.nodes["af"]["id"]
        )
        fresh = march_trend["new_cases"]
        assert fresh["total"] == 9  # eight B1, one B2; child 8 has no category
        assert fresh["by_age_group"] == {
            "under_6": 0,
            "from_6_to_23": 0,
            "from_24_to_59": 8,
            "from_60": 1,
            "not_recorded": 0,
        }
        assert fresh["criteria"] == {"oedema": 9, "muac": 9, "wfh": 0, "none": 0}
        assert fresh["referral"]["community"] == 9 and fresh["relapses"] == 0

    with subtests.test("children"):
        for (node, month), report in reports.items():
            for column, line in LIST_LINE.items():
                page = await get(
                    w,
                    f"{REPORTS}/monthly/children",
                    month=month,
                    line=line,
                    location_id=w.nodes[node]["id"],
                    page_size=100,
                )
                assert page["total"] == report["totals"][column], (node, month, line)
                assert len(page["items"]) == page["total"]
        deaths = await get(
            w,
            f"{REPORTS}/monthly/children",
            month="2025-04",
            line="e2",
            location_id=w.nodes["af"]["id"],
        )
        assert [item["admission_id"] for item in deaths["items"]] == [child[2]["id"]]
        assert deaths["items"][0]["date"] == "2025-04-02"
        received = await get(
            w,
            f"{REPORTS}/monthly/children",
            month="2025-04",
            line="c",
            location_id=w.nodes["afw"]["id"],
        )
        assert received["items"][0]["site"]["id"] == w.nodes["afw"]["id"]
        assert received["items"][0]["date"] == "2025-04-02"

    with subtests.test("read-only"):
        assert await audit_count(w) == before_audit


async def test_reader_without_list_or_hiv_permission(world):
    w = world
    await admit(w)
    await allow_otp(w, node="a", permissions=["reports.read"], code="report_reader")
    headers = await login(w.env, w.worker.email)
    report = await monthly(w, "af", "2025-03", headers=headers)
    assert report["totals"]["d"] == 1
    assert "hiv" not in report and "hiv_totals" in report["not_included"]
    refused = await get(
        w,
        f"{REPORTS}/monthly/children",
        headers=headers,
        expected=403,
        month="2025-03",
        line="d",
        location_id=w.nodes["af"]["id"],
    )
    assert refused["error"]["code"] == "AUTHZ_PERMISSION_DENIED"
    # A place outside the scope gives the same 404 as one that does not exist.
    outside = await monthly(w, "bf", "2025-03", headers=headers, expected=404)
    missing = await get(
        w,
        f"{REPORTS}/monthly",
        headers=headers,
        expected=404,
        month="2025-03",
        location_id="00000000-0000-0000-0000-000000000000",
    )
    for body in (outside, missing):
        body["error"].pop("request_id")
    assert outside == missing
    # Without a place: the places in scope only (State a).
    everything = await monthly(w, None, "2025-03", headers=headers)
    assert everything["totals"]["d"] == 1 and everything["row_level"] == "state"
    assert [r["place"]["id"] for r in everything["rows"]] == [w.nodes["a"]["id"]]
    # A caller without reports.read is refused.
    nobody = await login(w.env, w.other.email)
    await get(w, f"{REPORTS}/monthly", headers=nobody, expected=403, month="2025-03")


async def test_month_rules(world):
    w = world
    for bad in ("2025-13", "2025-1", "25-01", "2025-01-01"):
        response = await get(w, f"{REPORTS}/monthly", expected=400, month=bad)
        assert response["error"]["code"] == "REPORT_MONTH_INVALID"
    future = await get(w, f"{REPORTS}/monthly", expected=400, month="2999-01")
    assert future["error"]["code"] == "REPORT_MONTH_IN_FUTURE"
    # Before the first record: zeros, not an error.
    early = await monthly(w, "af", "2001-02")
    assert row(early["totals"]) == (0,) * len(COLUMNS)
    assert early["totals"]["rates"] is None
    await get(w, f"{REPORTS}/trend", expected=422, month="2025-03", months=25)
    await get(w, f"{REPORTS}/trend", expected=422, month="2025-03", months=0)


@contextmanager
def statements(engine):
    seen = []

    def count(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count)


async def test_number_of_statements_does_not_grow_with_months_or_places(world):
    w = world
    await admit(w)
    await admit(w, service_location_id=w.nodes["afw"]["id"])
    engine = w.env.database.engine
    with statements(engine) as short:
        await get(w, f"{REPORTS}/trend", month="2025-04", months=1)
    with statements(engine) as long:
        await get(w, f"{REPORTS}/trend", month="2025-04", months=24)
    assert len(short) == len(long)
    with statements(engine) as one:
        await monthly(w, "af", "2025-03")
    with statements(engine) as many:
        await monthly(w, "a", "2025-03")
    assert len(one) == len(many)
    with statements(engine) as everything:
        await monthly(w, None, "2025-03")
    assert len(everything) <= len(one) + 2


async def test_isolation_level_is_repeatable_read(world):
    w = world
    with statements(w.env.database.engine) as seen:
        await monthly(w, "af", "2025-03")
    assert any("REPEATABLE READ" in statement for statement in seen)
    assert UUID(w.nodes["af"]["id"])


# Section A cases beyond the worked example ----------------------------------------------------


async def children_total(w, node, month, line):
    page = await get(
        w,
        f"{REPORTS}/monthly/children",
        month=month,
        line=line,
        location_id=w.nodes[node]["id"] if node else None,
    )
    return page["total"]


async def test_refused_cancelled_and_active_transfer_and_sfp_count_once(world):
    w = world
    patient_id = (await new_child(w))["id"]
    sfp = await post(w, SFP, sfp_admission_body(w, patient_id))
    admission = await admit(w, patient_id=patient_id)
    assert admission["episode"]["id"] == sfp["episode"]["id"]
    await post(
        w,
        f"{OTP}/{admission['id']}/transfer-refusals",
        {"transfer_date": "2025-03-10", "reason_codes": ["anorexia"]},
    )
    first = await send(w, admission, to="inpatient_care", transfer_date="2025-03-12")
    await act(
        w,
        first,
        "cancel",
        {"cancelled_on": "2025-03-12", "cancellation_reason_as_recorded": "Entered in error"},
    )
    await send(w, admission, to="inpatient_care", transfer_date="2025-03-20")
    march = (await monthly(w, "af", "2025-03"))["totals"]
    assert (march["d"], march["f"], march["f_inpatient"], march["g"], march["h"]) == (1, 1, 1, 1, 0)
    assert await children_total(w, "af", "2025-03", "f") == 1
    assert await children_total(w, "af", "2025-03", "d") == 1


async def test_later_news_is_a_change_to_earlier_reports_and_e3_does_not_change(world):
    w = world
    same_month = await admit(w)
    await post(
        w,
        f"{OTP}/{same_month['id']}/exit",
        {
            "exit_category_code": "defaulter",
            "exit_date": "2025-03-10",
            "defaulter_confirmed_on": "2025-03-20",
        },
    )
    later = await admit(w)
    await post(
        w,
        f"{OTP}/{later['id']}/exit",
        {
            "exit_category_code": "defaulter",
            "exit_date": "2025-03-10",
            "defaulter_confirmed_on": "2025-04-05",
        },
    )
    died_same = await admit(w)
    died_same_exit = await exit_(w, died_same, "defaulter", "2025-03-10")
    await post(w, f"{EXITS}/{died_same_exit['id']}/death-report", {"learned_on": "2025-03-25"})
    died_later = await admit(w)
    died_later_exit = await exit_(w, died_later, "defaulter", "2025-03-10")
    await post(w, f"{EXITS}/{died_later_exit['id']}/death-report", {"learned_on": "2025-04-02"})
    withdrawn = await admit(w)
    withdrawn_exit = await exit_(w, withdrawn, "defaulter", "2025-03-10")
    detail = await post(
        w, f"{EXITS}/{withdrawn_exit['id']}/death-report", {"learned_on": "2025-04-03"}
    )
    report_row = detail["death_report"] if "death_report" in detail else detail
    await post(
        w,
        f"{EXITS}/{withdrawn_exit['id']}/death-report/withdraw",
        {
            "expected_updated_at": report_row["updated_at"],
            "withdrawn_on": "2025-04-04",
            "withdrawal_reason_as_recorded": "Wrong child",
        },
        expected=200,
    )
    march = await monthly(w, "af", "2025-03")
    april = await monthly(w, "af", "2025-04")
    assert march["totals"]["e3"] == 5 and march["totals"]["rates"]["defaulter"]["count"] == 5
    assert march["changes"] == {"confirmed_alive": 0, "death_reported": 1}
    assert april["changes"] == {"confirmed_alive": 1, "death_reported": 1}
    assert april["totals"]["e3"] == 0
    assert await children_total(w, "af", "2025-04", "k1") == 1
    assert await children_total(w, "af", "2025-04", "k2") == 1
    assert await children_total(w, "af", "2025-03", "k2") == 1


async def test_rutf_blank_and_zero_sachets_and_hiv_once_per_test(world):
    w = world
    first = await admit(w)
    for day, sachets in (("2025-03-10", 14), ("2025-03-17", None), ("2025-03-24", 0)):
        body = {
            "visit_date": day,
            "weight_kg": "7.4",
            "muac_mm": 116,
            "rutf_test_code": "good",
        }
        if sachets is not None:
            body["rutf_sachets_dispensed"] = sachets
        await post(w, f"{OTP}/{first['id']}/visits", body)

    async def hiv(admission, test_date, result):
        body = {"hiv_test_result_code": result}
        if test_date is not None:
            body["hiv_test_date"] = test_date
        await post(w, f"{OTP}/{admission['id']}/assessment", body)

    await hiv(first, "2025-03-05", "positive")
    await post(
        w,
        f"{OTP}/{first['id']}/exit",
        {
            "exit_category_code": "recovered",
            "exit_date": "2025-03-31",
            "discharge_rutf_sachets": 10,
        },
    )
    march = await monthly(w, "af", "2025-03")
    assert march["rutf"] == {
        "sachets_given": 24,
        "boxes_given": "0.2",
        "sachets_per_box": 150,
        "visits_without_sachets": 1,
    }

    moved = await admit(w)
    await hiv(moved, "2025-03-04", "negative")
    slip = await send(w, moved, to="outpatient_care", transfer_date="2025-03-06", dest="afw")
    received = await act(w, slip, "otp-admission", {"admission_date": "2025-03-07"}, expected=201)
    received_admission = received.get("admission", received)
    admission_id = received_admission.get("id") or received.get("otp_admission_id")
    await hiv({"id": admission_id}, "2025-03-04", "negative")
    undated = await admit(w)
    await hiv(undated, None, "positive")
    state = await monthly(w, "a", "2025-03")
    assert state["hiv"] == {"tested": 2, "positive": 1, "negative": 1, "no_test_date": 1}
    site_2 = await monthly(w, "afw", "2025-03")
    assert site_2["hiv"]["tested"] == 1
    # Never in the trend, the rows or a list.
    trend = await get(w, f"{REPORTS}/trend", month="2025-03", months=1)
    assert "hiv" not in str(trend).lower()
    assert all("hiv" not in r["totals"] for r in state["rows"])
    hidden = await get(w, f"{REPORTS}/monthly/children", expected=422, month="2025-03", line="hiv")
    assert "hiv" not in str(hidden.get("error", {}).get("message", "")).lower()


async def test_scope_by_site_ward_lga_state_and_all_places(world):
    w = world
    for node in ("af", "afw", "afl", "a1", "bf"):
        await admit(w, service_location_id=w.nodes[node]["id"])
    ward = await monthly(w, "aw1", "2025-03")
    assert ward["totals"]["d"] == 2 and ward["row_level"] == "site"
    assert {r["place"]["id"] for r in ward["rows"]} == {w.nodes["af"]["id"], w.nodes["afw"]["id"]}
    lga = await monthly(w, "a1", "2025-03")
    assert lga["totals"]["d"] == 4 and lga["row_level"] == "site"
    # A facility directly under the LGA and a record made on the LGA itself are rows.
    assert {r["place"]["id"] for r in lga["rows"]} == {
        w.nodes[node]["id"] for node in ("af", "afw", "afl", "a1")
    }
    assert lga["sites_with_records"] == 4
    assert lga["sending_date"]["level"] == "lga_to_state"
    state = await monthly(w, "a", "2025-03")
    assert state["totals"]["d"] == 4
    assert [r["place"]["id"] for r in state["rows"]] == [w.nodes["a1"]["id"]]
    everything = await monthly(w, None, "2025-03")
    assert everything["totals"]["d"] == 5 and everything["row_level"] == "state"
    assert {r["place"]["id"] for r in everything["rows"]} == {
        w.nodes["a"]["id"],
        w.nodes["b"]["id"],
    }
    assert everything["place"] == {"place": None, "lga": None, "state": None}
    assert everything["sending_date"] is None
    assert await children_total(w, None, "2025-03", "d") == 5


async def test_reports_read_migration_up_down_up(world):
    w = world
    migration = load_migration("d4e9b7a2c613")
    assert migration.down_revision == "c7f3a2d91e58"
    assert migration.PERMISSION_IDS["reports.read"] == uuid5(
        NAMESPACE_URL, "cmam-dhrs:permission:reports.read"
    )

    async def grants():
        async with w.env.database.session_factory() as db, db.begin():
            return set(
                (
                    await db.execute(
                        select(Role.code)
                        .join(RolePermission, RolePermission.role_id == Role.id)
                        .join(Permission, Permission.id == RolePermission.permission_id)
                        .where(Permission.code == "reports.read")
                    )
                ).scalars()
            )

    async def permissions():
        async with w.env.database.session_factory() as db, db.begin():
            return await db.scalar(select(func.count()).select_from(Permission))

    assert await grants() == {"system_administrator"} and await permissions() == 62
    async with w.env.database.engine.begin() as connection:
        for _ in range(2):
            await connection.run_sync(migration.seed_permissions)
    assert await grants() == {"system_administrator"} and await permissions() == 62
    await w.env.migrate("c7f3a2d91e58", downgrade=True)
    assert await grants() == set() and await permissions() == 61
    refused = await get(w, f"{REPORTS}/monthly", expected=403, month="2025-03")
    assert refused["error"]["code"] == "AUTHZ_PERMISSION_DENIED"
    await w.env.migrate()
    assert await grants() == {"system_administrator"} and await permissions() == 62
    await get(w, f"{REPORTS}/monthly", month="2025-03")
    # A conflicting permission row stops the migration.
    await w.env.migrate("c7f3a2d91e58", downgrade=True)
    async with w.env.database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (gen_random_uuid(), 'reports.read', 'Other', 'Other', true)"
            )
        )
    with pytest.raises(RuntimeError, match="'reports.read' conflicts with data"):
        await w.env.migrate()
    async with w.env.database.engine.begin() as connection:
        await connection.execute(text("DELETE FROM permissions WHERE code = 'reports.read'"))
    await w.env.migrate()
    assert await permissions() == 62


async def test_trend_timing_with_about_5000_enrollments(world, capsys):
    """Invented bulk rows (inserted directly: this is a timing test, not the worked example)."""
    w = world
    async with w.env.database.engine.begin() as connection:
        await connection.execute(
            text(
                """
                WITH component AS (
                    SELECT id FROM programme_components WHERE code = 'outpatient_care'
                ), actor AS (
                    SELECT id FROM user_accounts ORDER BY created_at LIMIT 1
                ), sites AS (
                    SELECT id, row_number() OVER (ORDER BY id) AS n FROM locations
                    WHERE type = 'facility'
                ), people AS (
                    INSERT INTO patients (id, first_name, last_name, first_name_normalized,
                        last_name_normalized, date_of_birth, registration_location_id,
                        registered_by_user_id)
                    SELECT gen_random_uuid(), 'Bulk', 'Child ' || g, 'bulk', 'child ' || g,
                        DATE '2023-01-01' + (g % 700),
                        (SELECT id FROM sites WHERE n = 1 + g % (SELECT count(*) FROM sites)),
                        (SELECT id FROM actor)
                    FROM generate_series(1, 5000) AS g
                    RETURNING id, registration_location_id
                ), episodes AS (
                    INSERT INTO cmam_episodes (id, patient_id, opened_on, opened_location_id,
                        opened_by_user_id)
                    SELECT gen_random_uuid(), p.id, DATE '2024-01-01', p.registration_location_id,
                        (SELECT id FROM actor)
                    FROM people p
                    RETURNING id, opened_location_id
                )
                INSERT INTO component_enrollments (id, episode_id, component_id,
                    service_location_id, enrolled_on, enrolled_by_user_id)
                SELECT gen_random_uuid(), e.id, (SELECT id FROM component), e.opened_location_id,
                    DATE '2024-01-01' + (abs(hashtext(e.id::text)) % 700),
                    (SELECT id FROM actor)
                FROM episodes e
                """
            )
        )
    started = time.perf_counter()
    trend = await get(w, f"{REPORTS}/trend", month="2025-12", months=24)
    elapsed = time.perf_counter() - started
    with capsys.disabled():
        print(f"\nTREND TIMING: 24 months, about 5,000 enrollments: {elapsed:.2f} s")
    assert len(trend["months"]) == 24
    assert trend["months"][-1]["h"] == 5000
    assert elapsed < 5
    started = time.perf_counter()
    await monthly(w, None, "2025-06")
    elapsed = time.perf_counter() - started
    with capsys.disabled():
        print(f"MONTHLY TIMING: all places, about 5,000 enrollments: {elapsed:.2f} s")
    assert elapsed < 5
