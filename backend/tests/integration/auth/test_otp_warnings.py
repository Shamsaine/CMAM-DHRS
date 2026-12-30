"""Stage 18: the weight-for-height lookup and OTP warnings routes (P31-P46), read-only."""

import itertools
from datetime import date, timedelta

import pytest
from sqlalchemy import event, func, select, text, update
from test_locations import login
from test_otp_admissions import OTP, allow_otp, otp_body
from test_otp_exits import EXIT_ALL, error_code, record_exit
from test_otp_nigerian import ASSESSMENT_PERMISSIONS, HIV, TREATMENT_PERMISSIONS
from test_transfers import TRANSFER_PERMISSIONS, refuse, send

from cmam_dhrs.db.base import Base
from cmam_dhrs.modules.clinical_rules.models import ClinicalRuleSet
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
WFH = "/api/v1/otp/weight-for-height"
PATIENTS = "/api/v1/patients"
VISITS_ONLY = ["patients.read", "otp.admissions.read", "otp.visits.read", "otp.visits.create"]
ALL = (
    EXIT_ALL
    + ASSESSMENT_PERMISSIONS
    + TREATMENT_PERMISSIONS
    + TRANSFER_PERMISSIONS
    + ["otp.home_visits.read"]
)
CHILDREN = itertools.count(1)


async def child(w, sex="male"):
    index = next(CHILDREN)
    body = {
        "first_name": f"Warn{index}",
        "last_name": "Child",
        "date_of_birth": (date(2023, 1, 5) + timedelta(days=index)).isoformat(),
        "registration_location_id": w.nodes["af"]["id"],
    }
    if sex is not None:
        body["sex_code"] = sex
    response = await w.env.client.post(PATIENTS, headers=w.headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def admit(w, *, sex="male", headers=None, **changes):
    patient = await child(w, sex)
    response = await w.env.client.post(
        OTP, headers=headers or w.worker_headers, json=otp_body(w, patient["id"], **changes)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def visit(w, admission_id, visit_date, **body):
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/visits",
        headers=w.worker_headers,
        json={"visit_date": visit_date, **body},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def warnings(w, admission_id, *, headers=None, expected=200):
    response = await w.env.client.get(
        f"{OTP}/{admission_id}/warnings", headers=headers or w.worker_headers
    )
    assert response.status_code == expected, response.text
    return response.json()


def codes(body):
    return {item["code"]: item for item in body["warnings"]}


def unchecked(body):
    return {item["code"]: item["reason"] for item in body["cannot_be_checked"]}


async def losing_weight(w, **changes):
    """Admission 7.250 kg, then four lower weights in a row (Table 4.14 referral)."""
    admission = await admit(w, **changes)
    for days, weight in ((7, "7.100"), (14, "7.000"), (21, "6.900"), (28, "6.800")):
        when = (date(2025, 3, 3) + timedelta(days=days)).isoformat()
        await visit(w, admission["id"], when, weight_kg=weight, muac_mm=113)
    return admission


async def snapshot(w):
    """Row count and latest updated_at of every table."""
    result = {}
    async with w.env.database.session_factory() as db, db.begin():
        for table in Base.metadata.sorted_tables:
            columns = [func.count()]
            if "updated_at" in table.c:
                columns.append(func.max(table.c.updated_at))
            result[table.name] = tuple(
                (await db.execute(select(*columns).select_from(table))).one()
            )
    return result


# Weight-for-height lookup -----------------------------------------------------------------------


async def test_weight_for_height_lookup_reads_the_printed_band(world, account_factory):
    w = world
    assert (
        await w.env.client.get(WFH, params={"height_length_cm": "80", "weight_kg": "8"})
    ).status_code == 401
    nothing = await account_factory("wfh_nothing@example.com")
    await allow_otp(w, user=nothing.id, permissions=["patients.read"], code="wfh_n")
    response = await w.env.client.get(
        WFH,
        headers=await login(w.env, nothing.email),
        params={"sex": "male", "height_length_cm": "80", "weight_kg": "8"},
    )
    assert response.status_code == 403
    # otp.admissions.read at any one site is enough: the table is global data.
    await allow_otp(w, node="bf", permissions=["otp.admissions.read"], code="wfh_reader")

    async def get(**params):
        response = await w.env.client.get(WFH, headers=w.worker_headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    boy = await get(sex="male", height_length_cm="80.4", weight_kg="7.9")
    assert (boy["band"], boy["rounded_height_cm"], boy["position"]) == (
        "below_minus_3",
        "80.5",
        "length",
    )
    assert (boy["below_minus_3_kg"], boy["below_minus_2_kg"], boy["median_kg"]) == (
        "8.3",
        "9.0",
        "10.5",
    )
    assert boy["table_rule_key"] == "classification.wfh_table.boys"
    assert (boy["rule_set_code"], boy["rule_set_status"]) == ("ng_fmoh_cmam_2010", "provisional")
    assert boy["source_reference"] == "2010 guideline, Annex 14 (boys), p.95 [PDF 86]"
    assert "No numeric z-score" in boy["note"]
    girl = await get(sex="female", height_length_cm="80.4", weight_kg="7.9")
    assert girl["band"] == "minus_3_to_minus_2" and girl["below_minus_3_kg"] == "7.9"
    assert (await get(sex="male", height_length_cm="84.7", weight_kg="9.6"))["position"] == "length"
    tall = await get(sex="male", height_length_cm="84.8", weight_kg="9.6")
    assert (tall["rounded_height_cm"], tall["position"]) == ("85.0", "height")
    no_sex = await get(height_length_cm="80.4", weight_kg="7.9")
    assert (no_sex["band"], no_sex["reason"], no_sex["position"]) == (None, "sex_missing", None)
    outside = await get(sex="female", height_length_cm="115.3", weight_kg="20")
    assert (outside["band"], outside["reason"], outside["rounded_height_cm"]) == (
        None,
        "outside_table",
        "115.5",
    )
    for params in (
        {"sex": "other", "height_length_cm": "80", "weight_kg": "8"},
        {"sex": "male", "height_length_cm": "-1", "weight_kg": "8"},
        {"sex": "male", "weight_kg": "8"},
        {"sex": "male", "height_length_cm": "80", "weight_kg": "8", "patient_id": "x"},
    ):
        response = await w.env.client.get(WFH, headers=w.worker_headers, params=params)
        assert response.status_code == 422, params


# Warnings: content -----------------------------------------------------------------------------


async def test_child_losing_weight_gets_referral_warnings_only_as_advice(world):
    w = world
    await allow_otp(w, permissions=ALL)
    admission = await losing_weight(w)
    before = await snapshot(w)
    body = await warnings(w, admission["id"])
    assert await snapshot(w) == before  # reading changes nothing and writes no audit event
    assert body["enrollment_status"] == "active"
    assert body["evaluated_on"] == utc_now().date().isoformat()
    assert (body["rule_set_code"], body["rule_set_status"]) == ("ng_fmoh_cmam_2010", "provisional")
    assert "no warning does not mean that the child is well" in body["note"].lower()
    found = codes(body)
    assert found["WEIGHT_LOSS_REFER"]["action"] == "refer_sc"
    assert found["WEIGHT_LOSS_REFER"]["values"]["count"] == 4
    assert found["WEIGHT_LOSS_REFER"]["flags"]["possible_oedema_loss"] is True  # ++ at admission
    assert "WEIGHT_LOSS_HOME_VISIT" not in found  # the referral version replaces it
    assert found["WEEK3_BELOW_ADMISSION_WEIGHT"]["action"] == "refer_sc"
    assert found["BELOW_ADMISSION_WEIGHT"]["action"] == "home_visit"
    assert found["LOW_WEIGHT_GAIN"]["action"] == "investigate"  # no oedema recorded at the visits
    assert found["VITAMIN_A_WITH_OEDEMA"]["action"] == "information"
    assert found["DISCHARGE_CRITERIA"]["action"] == "discharge_check"
    assert found["TWELVE_WEEKS"]["action"] == "information"
    actions = [item["action"] for item in body["warnings"]]
    order = [
        "refer_sc",
        "home_visit",
        "investigate",
        "admission_check",
        "discharge_check",
        "record_check",
        "information",
    ]
    assert actions == sorted(actions, key=order.index)
    assert body["facts"]["weight_series"][-1] == {
        "date": "2025-03-31",
        "visit_position": 5,
        "weight_kg": "6.800",
        "change_kg": "-0.100",
    }
    assert body["facts"]["ration"]["sachets_per_day"] == "2.5"
    assert body["facts"]["latest_weight_for_height"]["height_on"] == "2025-03-03"
    assert {item["criterion"] for item in body["not_covered"]} >= {
        "Repeated vomiting",
        "Convulsions or fits",
    }
    # Nothing was recorded from the warnings: no home visit, transfer, exit or tick.
    async with w.env.database.session_factory() as db, db.begin():
        for table in ("otp_home_visits", "component_transfers", "otp_exit_records"):
            assert not await db.scalar(text(f"SELECT count(*) FROM {table}"))
        ticks = await db.execute(
            text("SELECT weight_loss, no_weight_change, wfh_value FROM otp_follow_up_visits")
        )
        assert {tuple(row) for row in ticks} == {(None, None, None)}


async def test_a_child_doing_well_and_a_child_with_missing_data(world):
    w = world
    await allow_otp(w, permissions=ALL)
    well = await admit(
        w,
        bilateral_pitting_oedema_code="no_oedema",
        admission_criterion_oedema=False,
        wfh_value=None,
        wfh_reference_standard=None,
    )
    for days, weight, muac in ((7, "7.600", 118), (14, "8.000", 126), (21, "8.400", 127)):
        when = (date(2025, 3, 3) + timedelta(days=days)).isoformat()
        await visit(
            w,
            well["id"],
            when,
            weight_kg=weight,
            muac_mm=muac,
            bilateral_pitting_oedema_code="no_oedema",
            temperature_c="36.8",
            respiratory_rate_per_min=30,
            dehydrated=False,
            palmar_pallor_anaemia=False,
            rutf_test_code="good",
        )
    body = await warnings(w, well["id"])
    found = codes(body)
    assert not {"refer_sc", "home_visit", "investigate"} & {
        item["action"] for item in body["warnings"]
    }
    criteria = found["DISCHARGE_CRITERIA"]["values"]["criteria"]
    assert [c["status"] for c in criteria] == ["met", "staff_judge", "staff_judge"]
    assert {"TEMPERATURE", "RESPIRATORY_RATE", "APPETITE_TEST", "WEIGHT_LOSS_REFER"} <= set(
        body["checked_without_warning"]
    )
    assert "FOUR_WEEKS" not in found and "TWELVE_WEEKS" not in found
    sparse = await admit(
        w,
        sex=None,
        bilateral_pitting_oedema_code=None,
        muac_mm=None,
        weight_kg=None,
        height_length_cm=None,
        wfh_value=None,
        wfh_reference_standard=None,
        admission_criterion_oedema=False,
        admission_criterion_muac=False,
        entry_category_code=None,
        entry_subtype_code=None,
        referral_source_code=None,
    )
    await visit(w, sparse["id"], "2025-03-10")
    body = await warnings(w, sparse["id"])
    missing = unchecked(body)
    for code in (
        "WEIGHT_LOSS_REFER",
        "OEDEMA_ONSET",
        "TEMPERATURE",
        "DISCHARGE_CRITERIA",
        "ADMISSION_CRITERIA_NOT_MET",
        "FROM_SC_FIRST_WEEK",
    ):
        assert missing[code] == "missing_data", code
    assert body["facts"]["latest_weight_for_height"] is None
    assert body["facts"]["ration"]["reason"] == "missing_data"


async def test_not_visible_checks_name_the_check_only(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    admission = await losing_weight(w)
    assessment = await w.env.client.post(
        f"{OTP}/{admission['id']}/assessment",
        headers=w.worker_headers,
        json={"temperature_c": "39.0", "chest_indrawing": True},
    )
    assert assessment.status_code == 201, assessment.text
    treated = await w.env.client.post(
        f"{OTP}/{admission['id']}/treatments",
        headers=w.worker_headers,
        json={"medication_code": "vitamin_a", "timing_code": "admission", "given_on": "2025-03-03"},
    )
    assert treated.status_code == 201, treated.text
    await refuse(w, admission["id"], transfer_date="2025-03-20")
    full = await warnings(w, admission["id"])
    found = codes(full)
    assert found["ADMISSION_COMPLICATION"]["values"]["signs"] == ["chest_indrawing", "temperature"]
    assert (
        found["VITAMIN_A_WITH_OEDEMA"]["flags"]["vitamin_a_recorded_while_oedema_recorded"] is True
    )
    assert found["REFUSED_SC"]["values"]["refused_on"] == ["2025-03-20"]
    viewer = await account_factory("warn_viewer@example.com")
    await allow_otp(w, user=viewer.id, permissions=VISITS_ONLY, code="warn_viewer")
    limited = await warnings(w, admission["id"], headers=await login(w.env, viewer.email))
    hidden = unchecked(limited)
    for code in (
        "ADMISSION_COMPLICATION",
        "RESPIRATION_BAND_DIFFERS",
        "VITAMIN_A_RECORD",
        "REFUSED_SC",
    ):
        assert hidden[code] == "not_visible", code
    assert {"ADMISSION_COMPLICATION", "REFUSED_SC"}.isdisjoint(codes(limited))
    assert (
        "vitamin_a_recorded_while_oedema_recorded"
        not in codes(limited)["VITAMIN_A_WITH_OEDEMA"]["flags"]
    )
    serialized = str(limited)
    assert "chest_indrawing" not in serialized and "2025-03-20" not in serialized


async def test_authorisation_scope_and_ended_care(world, account_factory):
    w = world
    await allow_otp(w, permissions=ALL)
    admission = await losing_weight(w)
    url = f"{OTP}/{admission['id']}/warnings"
    assert (await w.env.client.get(url)).status_code == 401
    plain = await account_factory("warn_plain@example.com")
    await allow_otp(
        w, user=plain.id, permissions=["patients.read", "otp.admissions.read"], code="wp"
    )
    assert (await w.env.client.get(url, headers=await login(w.env, plain.email))).status_code == 403
    remote = await account_factory("warn_remote@example.com")
    await allow_otp(w, user=remote.id, node="bf", permissions=ALL, code="wr")
    hidden = await w.env.client.get(url, headers=await login(w.env, remote.email))
    assert hidden.status_code == 404 and error_code(hidden) == "OTP_ADMISSION_NOT_FOUND"
    missing = await w.env.client.get(
        f"{OTP}/{'0' * 8}-0000-0000-0000-{'0' * 12}/warnings", headers=w.worker_headers
    )
    assert missing.status_code == 404 and error_code(missing) == "OTP_ADMISSION_NOT_FOUND"
    await record_exit(w, admission["id"], exit_date="2025-04-01")
    ended = await warnings(w, admission["id"])
    assert ended["enrollment_status"] == "ended"
    assert ended["warnings"] == ended["cannot_be_checked"] == ended["checked_without_warning"] == []
    assert ended["facts"] is None and "not evaluated" in ended["note"]


async def test_no_rule_set_in_force_means_cannot_be_checked(world):
    w = world
    await allow_otp(w, permissions=ALL)
    admission = await losing_weight(w)
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(ClinicalRuleSet)
            .where(ClinicalRuleSet.code == "ng_fmoh_cmam_2010")
            .values(status="retired", retired_at=utc_now())
        )
    body = await warnings(w, admission["id"])
    assert body["rule_set_code"] is None and body["rule_set_status"] is None
    reasons = unchecked(body)
    for code in (
        "WEIGHT_LOSS_REFER",
        "WEEK3_BELOW_ADMISSION_WEIGHT",
        "TWELVE_WEEKS",
        "DISCHARGE_CRITERIA",
    ):
        assert reasons[code] == "no_rule_value", code
    assert not {"refer_sc", "home_visit", "investigate"} & {
        item["action"] for item in body["warnings"]
    }
    lookup = await w.env.client.get(
        WFH,
        headers=w.worker_headers,
        params={"sex": "male", "height_length_cm": "80", "weight_kg": "8"},
    )
    assert lookup.json()["band"] is None and lookup.json()["reason"] == "no_rule_value"


async def test_warnings_use_a_constant_number_of_queries(world):
    w = world
    await allow_otp(w, permissions=ALL)
    short = await admit(w)
    await visit(w, short["id"], "2025-03-10", weight_kg="7.1")
    long = await losing_weight(w)
    for days in range(35, 120, 7):
        await visit(
            w, long["id"], (date(2025, 3, 3) + timedelta(days=days)).isoformat(), weight_kg="7.0"
        )
    statements = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = w.env.database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        await warnings(w, short["id"])
        small = len(statements)
        statements.clear()
        await warnings(w, long["id"])
        large = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    print(f"warnings queries: {small} (1 visit) and {large} (16 visits)")
    assert small == large and large <= 20


async def test_hiv_data_never_changes_the_response(world):
    w = world
    await allow_otp(w, permissions=ALL + [HIV])
    admission = await losing_weight(w)
    url = f"{OTP}/{admission['id']}/assessment"
    created = await w.env.client.post(url, headers=w.worker_headers, json={"temperature_c": "37.0"})
    assert created.status_code == 201, created.text
    other = await login(w.env, w.other.email)
    await allow_otp(w, user=w.other.id, permissions=ALL, code="no_hiv")
    before = {
        "hiv": await warnings(w, admission["id"]),
        "plain": await warnings(w, admission["id"], headers=other),
    }
    patched = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": created.json()["updated_at"],
            "hiv_test_date": "2025-03-03",
            "hiv_test_result_code": "positive",
            "on_art": True,
            "on_cotrimoxazole_prophylaxis": True,
        },
    )
    assert patched.status_code == 200, patched.text
    for code in ("art", "cotrimoxazole_prophylaxis"):
        response = await w.env.client.post(
            f"{OTP}/{admission['id']}/treatments",
            headers=w.worker_headers,
            json={"medication_code": code, "timing_code": "admission", "given_on": "2025-03-03"},
        )
        assert response.status_code == 201, response.text
    after = {
        "hiv": await warnings(w, admission["id"]),
        "plain": await warnings(w, admission["id"], headers=other),
    }
    assert after == before
    assert after["hiv"] == after["plain"]
    for value in ("hiv", "positive", "cotrimoxazole", '"art"'):
        assert value not in str(after["hiv"]).lower(), value


# No oedema --------------------------------------------------------------------------------------


async def test_no_oedema_is_valid_wherever_the_set_is_used(world):
    w = world
    await allow_otp(w, permissions=ALL + ["transfers.create"])
    values = await w.env.client.get(
        "/api/v1/reference-data/sets/ng_otp_oedema_grade/values", headers=w.headers
    )
    assert [(v["code"], v["label"]) for v in values.json()["items"]] == [
        ("plus", "+"),
        ("plus_plus", "++"),
        ("plus_plus_plus", "+++"),
        ("no_oedema", "No oedema"),
    ]
    # Ticked oedema criterion with "No oedema" is allowed and becomes a record check.
    admission = await admit(
        w, bilateral_pitting_oedema_code="no_oedema", admission_criterion_oedema=True
    )
    assert admission["bilateral_pitting_oedema"] == {"code": "no_oedema", "label": "No oedema"}
    recorded = await visit(
        w, admission["id"], "2025-03-10", bilateral_pitting_oedema_code="no_oedema"
    )
    assert recorded["bilateral_pitting_oedema"]["code"] == "no_oedema"
    later = await visit(w, admission["id"], "2025-03-17", bilateral_pitting_oedema_code="plus")
    body = await warnings(w, admission["id"])
    found = codes(body)
    assert found["CRITERION_TICK_DIFFERS"]["values"]["differences"][0]["criterion"] == "oedema"
    assert found["OEDEMA_ONSET"]["action"] == "refer_sc"
    assert "VITAMIN_A_WITH_OEDEMA" in body["checked_without_warning"]  # "No oedema" at admission
    slip = (await send(w, admission["id"], to="inpatient_care", oedema_code="no_oedema")).json()
    no_oedema = {"code": "no_oedema", "label": "No oedema"}
    assert slip["condition_on_transfer"]["oedema"] == no_oedema  # recorded on the transfer
    assert slip["otp_admission_data"]["oedema"] == no_oedema  # read live from the admission
    assert later["bilateral_pitting_oedema"]["code"] == "plus"
    # A blank still means "not recorded".
    blank = await admit(w, bilateral_pitting_oedema_code=None, admission_criterion_oedema=False)
    assert blank["bilateral_pitting_oedema"] is None
    assert unchecked(await warnings(w, blank["id"]))["VITAMIN_A_WITH_OEDEMA"] == "missing_data"
