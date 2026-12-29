"""Stage 15 Part B: OTP readmission rules, patient admissions history and read-only guidance."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from test_locations import login
from test_otp_admissions import OTP, OTP_PERMISSIONS, allow_otp, otp_body
from test_otp_exits import EXIT_ALL, EXITS, admitted, error_code, new_child, record_exit

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
HISTORY = "/api/v1/otp/patients/{}/admissions-history"
GUIDANCE = "/api/v1/otp/guidance"
EXIT_KEYS = [
    "otp.discharge.recovered_criteria",
    "otp.discharge.muac_above_mm",
    "otp.discharge.consecutive_visits",
    "otp.discharge.rutf_sachets",
    "otp.defaulter.consecutive_absences",
    "otp.non_recovered.weeks",
]
READMISSION_KEYS = ["otp.relapse.window_months", "otp.returned_defaulter.window_months"]


async def readmit(world, child, *, expected=201, headers=None, **changes):
    body = otp_body(world, child["id"], **changes)
    response = await world.env.client.post(OTP, headers=headers or world.worker_headers, json=body)
    assert response.status_code == expected, response.text
    return response


async def exited(world, *, category="recovered", exit_date="2025-04-28", **admission):
    child, first = await admitted(world, **admission)
    await record_exit(world, first["id"], exit_category_code=category, exit_date=exit_date)
    return child, first


# Readmission --------------------------------------------------------------------------------


async def test_relapse_readmission_after_recovered_exit(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, first = await exited(w)

    early = await readmit(w, child, expected=400, admission_date="2025-04-27")
    assert error_code(early) == "OTP_ADMISSION_BEFORE_PREVIOUS_EXIT"
    second = (
        await readmit(
            w,
            child,
            admission_date="2025-04-28",  # on the exit date itself is allowed
            entry_category_code="new_case",
            entry_subtype_code="relapse",
            card_relapse=True,
            previous_otp_admission_id=first["id"],
        )
    ).json()
    assert second["previous_otp_admission_id"] == first["id"]
    # The earlier Episode was closed by the exit, so the readmission opens a new one.
    assert second["episode"]["id"] != first["episode"]["id"]
    assert second["episode"]["opened_on"] == "2025-04-28"
    # Windows are not enforced (hints only) and the card ticks stay record-only (P5).
    child_two, earlier = await exited(w, exit_date="2025-03-10")
    late = await readmit(
        w,
        child_two,
        admission_date="2026-03-10",
        entry_category_code="new_case",
        entry_subtype_code="relapse",
        card_relapse=False,
        card_defaulter=True,
        previous_otp_admission_id=earlier["id"],
    )
    assert late.json()["previous_otp_admission_id"] == earlier["id"]


async def test_returned_defaulter_and_category_mismatch(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, defaulted = await exited(w, category="defaulter")
    mismatch = await readmit(
        w,
        child,
        expected=400,
        admission_date="2025-05-05",
        entry_category_code="new_case",
        entry_subtype_code="relapse",
        previous_otp_admission_id=defaulted["id"],
    )
    assert error_code(mismatch) == "OTP_PREVIOUS_EXIT_CATEGORY_MISMATCH"
    returned = (
        await readmit(
            w,
            child,
            admission_date="2025-05-05",
            entry_category_code="old_case",
            entry_subtype_code="returned_defaulter",
            previous_otp_admission_id=defaulted["id"],
        )
    ).json()
    assert returned["entry_subtype"]["code"] == "returned_defaulter"

    child_two, recovered = await exited(w, category="recovered")
    wrong = await readmit(
        w,
        child_two,
        expected=400,
        admission_date="2025-05-05",
        entry_category_code="old_case",
        entry_subtype_code="returned_defaulter",
        previous_otp_admission_id=recovered["id"],
    )
    assert error_code(wrong) == "OTP_PREVIOUS_EXIT_CATEGORY_MISMATCH"
    # Other sub-types may link to any exited admission; unlinked readmissions are allowed.
    transfer = await readmit(
        w,
        child_two,
        admission_date="2025-05-05",
        entry_category_code="old_case",
        entry_subtype_code="transfer_from_other_otp",
        previous_otp_admission_id=recovered["id"],
    )
    assert transfer.json()["previous_otp_admission_id"] == recovered["id"]
    for category in ("died", "non_recovered"):
        child_three, _ = await exited(w, category=category)
        unlinked = await readmit(
            w,
            child_three,
            admission_date="2025-05-05",
            entry_category_code="new_case",
            entry_subtype_code="relapse",
        )
        assert unlinked.json()["previous_otp_admission_id"] is None


async def test_card_ticks_are_accepted_in_any_combination_with_any_subtype(world):
    """P5: the Readmission / Relapse / Defaulter ticks are stored as ticked, never checked."""
    w = world
    await allow_otp(w)
    subtypes = [
        ("new_case", "new_admission"),
        ("new_case", "relapse"),
        ("old_case", "from_stabilisation_care"),
        ("old_case", "transfer_from_other_otp"),
        ("old_case", "returned_defaulter"),
    ]
    combinations = [(a, b, c) for a in (False, True) for b in (False, True) for c in (False, True)]
    for index, ticks in enumerate(combinations):
        category, subtype = subtypes[index % len(subtypes)]
        child = await new_child(w)
        created = await readmit(
            w,
            child,
            entry_category_code=category,
            entry_subtype_code=subtype,
            card_readmission=ticks[0],
            card_relapse=ticks[1],
            card_defaulter=ticks[2],
        )
        body = created.json()
        assert body["entry_subtype"]["code"] == subtype
        assert (body["card_readmission"], body["card_relapse"], body["card_defaulter"]) == ticks
        assert body["previous_otp_admission_id"] is None
    # Every sub-type was used at least once, and all 8 tick combinations were accepted.
    assert len(combinations) == 8 and len(combinations) > len(subtypes)


async def test_invalid_links_are_indistinguishable(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, first = await exited(w)
    other_child, other_exited = await exited(w)
    open_child, still_open = await admitted(w)
    # Unknown, another Patient's, and an admission without an exit (the link is examined before
    # any lifecycle change, so the still-active enrollment is never reached).
    cases = [
        (child, str(uuid4())),
        (child, other_exited["id"]),
        (open_child, still_open["id"]),
    ]
    for target, previous in cases:
        response = await readmit(
            w,
            target,
            expected=400,
            admission_date="2025-05-05",
            previous_otp_admission_id=previous,
        )
        assert error_code(response) == "OTP_PREVIOUS_ADMISSION_INVALID", previous
    assert other_child["id"] != child["id"]

    second = (await readmit(w, child, admission_date="2025-05-05")).json()
    url = f"{OTP}/{second['id']}"
    for previous in (second["id"], still_open["id"], other_exited["id"], str(uuid4())):
        response = await w.env.client.patch(
            url,
            headers=w.worker_headers,
            json={
                "expected_updated_at": second["updated_at"],
                "previous_otp_admission_id": previous,
            },
        )
        assert response.status_code == 400 and error_code(response) == (
            "OTP_PREVIOUS_ADMISSION_INVALID"
        ), previous
    # A link never points forward in time: the earlier admission cannot link to the later one.
    await record_exit(w, second["id"], exit_date="2025-06-02")
    backwards = await w.env.client.patch(
        f"{OTP}/{first['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": first["updated_at"],
            "previous_otp_admission_id": second["id"],
        },
    )
    assert backwards.status_code == 400
    assert error_code(backwards) == "OTP_PREVIOUS_ADMISSION_INVALID"

    # The link is correctable, and so is the sub-type, both revalidated together.
    linked = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": second["updated_at"],
            "previous_otp_admission_id": first["id"],
        },
    )
    assert linked.status_code == 200, linked.text
    as_defaulter = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": linked.json()["updated_at"],
            "entry_category_code": "old_case",
            "entry_subtype_code": "returned_defaulter",
        },
    )
    assert error_code(as_defaulter) == "OTP_PREVIOUS_EXIT_CATEGORY_MISMATCH"
    unlinked = await w.env.client.patch(
        url,
        headers=w.worker_headers,
        json={
            "expected_updated_at": linked.json()["updated_at"],
            "entry_category_code": "old_case",
            "entry_subtype_code": "returned_defaulter",
            "previous_otp_admission_id": None,
        },
    )
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["previous_otp_admission_id"] is None


async def test_hidden_previous_admission_is_not_revealed(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL, code="af_staff")
    await allow_otp(w, node="bf", permissions=EXIT_ALL, code="bf_staff")
    child = await new_child(w)
    first = (
        await readmit(
            w, child, service_location_id=w.nodes["bf"]["id"], admission_date="2025-03-03"
        )
    ).json()
    await record_exit(w, first["id"], exit_date="2025-04-28")
    # A user who reads OTP only at af cannot use (or detect) the bf admission.
    await allow_otp(w, user=w.other.id, permissions=EXIT_ALL, code="af_only")
    af_only = await login(w.env, w.other.email)
    hidden = await readmit(
        w,
        child,
        expected=400,
        headers=af_only,
        admission_date="2025-05-05",
        previous_otp_admission_id=first["id"],
    )
    missing = await readmit(
        w,
        child,
        expected=400,
        headers=af_only,
        admission_date="2025-05-05",
        previous_otp_admission_id=str(uuid4()),
    )
    assert error_code(hidden) == error_code(missing) == "OTP_PREVIOUS_ADMISSION_INVALID"
    assert hidden.json()["error"]["message"] == missing.json()["error"]["message"]
    # The date rule still applies across sites (it reveals no record).
    early = await readmit(w, child, expected=400, headers=af_only, admission_date="2025-04-01")
    assert error_code(early) == "OTP_ADMISSION_BEFORE_PREVIOUS_EXIT"


async def test_exit_date_cannot_move_after_a_later_admission(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, first = await exited(w, exit_date="2025-04-28")
    await readmit(w, child, admission_date="2025-05-05")
    exit_view = (
        await w.env.client.get(f"{OTP}/{first['id']}/exit", headers=w.worker_headers)
    ).json()
    moved = await w.env.client.patch(
        f"{EXITS}/{exit_view['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": exit_view["updated_at"], "exit_date": "2025-05-06"},
    )
    assert moved.status_code == 400 and error_code(moved) == "OTP_EXIT_DATE_INVALID"
    same_day = await w.env.client.patch(
        f"{EXITS}/{exit_view['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": exit_view["updated_at"], "exit_date": "2025-05-05"},
    )
    assert same_day.status_code == 200, same_day.text
    assert same_day.json()["admission"]["episode"]["closed_on"] == "2025-05-05"


# History ------------------------------------------------------------------------------------


async def test_history_lists_newest_first_with_plain_facts(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, first = await exited(w, exit_date="2025-04-28")
    second = (
        await readmit(
            w,
            child,
            admission_date="2025-05-12",
            entry_subtype_code="relapse",
            previous_otp_admission_id=first["id"],
        )
    ).json()
    url = HISTORY.format(child["id"])
    page = await w.env.client.get(url, headers=w.worker_headers)
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["total"] == 2 and body["patient_id"] == child["id"]
    newest, oldest = body["items"]
    assert newest["otp_admission_id"] == second["id"]
    assert newest["previous_otp_admission_id"] == first["id"]
    assert newest["enrollment_status"] == "active" and newest["exit"] is None
    assert newest["episode"]["status"] == "open"
    assert newest["days_since_previous_exit"] == 14
    assert newest["entry_subtype"] == {"code": "relapse", "label": "Relapse"}
    assert oldest["otp_admission_id"] == first["id"]
    assert oldest["exit_visible"] is True
    assert oldest["exit"] == {
        "exit_category": {"code": "recovered", "label": "Recovered"},
        "exit_date": "2025-04-28",
        "defaulter_confirmation": None,
        "death_reported": False,
    }
    assert oldest["episode"] == {
        "id": first["episode"]["id"],
        "status": "closed",
        "closed_on": "2025-04-28",
    }
    assert oldest["days_since_previous_exit"] is None
    assert oldest["form_version"] == "ng_fmoh_2010_annex6_otp_card"
    # No rule value is attached to any item.
    assert not {"rule_set_code", "window_months", "within_window"} & set(newest)

    paged = await w.env.client.get(url, headers=w.worker_headers, params={"page_size": 1})
    assert paged.json()["total"] == 2 and len(paged.json()["items"]) == 1
    second_page = await w.env.client.get(
        url, headers=w.worker_headers, params={"page_size": 1, "page": 2}
    )
    assert second_page.json()["items"][0]["otp_admission_id"] == first["id"]


async def test_history_never_reveals_hidden_admissions_or_exits(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL, code="af_staff")
    await allow_otp(w, node="bf", permissions=EXIT_ALL, code="bf_staff")
    child = await new_child(w)
    remote = (
        await readmit(
            w, child, service_location_id=w.nodes["bf"]["id"], admission_date="2025-03-03"
        )
    ).json()
    await record_exit(w, remote["id"], exit_date="2025-04-28")
    local = (await readmit(w, child, admission_date="2025-05-12")).json()

    await allow_otp(w, user=w.other.id, permissions=EXIT_ALL, code="af_only")
    af_only = await login(w.env, w.other.email)
    url = HISTORY.format(child["id"])
    body = (await w.env.client.get(url, headers=af_only)).json()
    assert body["total"] == 1
    assert [item["otp_admission_id"] for item in body["items"]] == [local["id"]]
    # The hidden exit is not used for the date difference either.
    assert body["items"][0]["days_since_previous_exit"] is None

    # Without otp.exits.read the exit is hidden but the admission is listed.
    await allow_otp(
        w,
        user=w.other.id,
        node="bf",
        permissions=OTP_PERMISSIONS + ["patients.read"],
        code="bf_admissions_only",
    )
    reader = await login(w.env, w.other.email)
    body = (await w.env.client.get(url, headers=reader)).json()
    assert body["total"] == 2
    hidden_exit = next(i for i in body["items"] if i["otp_admission_id"] == remote["id"])
    assert hidden_exit["exit_visible"] is False and hidden_exit["exit"] is None
    assert hidden_exit["enrollment_status"] == "ended"
    shown = next(i for i in body["items"] if i["otp_admission_id"] == local["id"])
    assert shown["days_since_previous_exit"] is None

    assert (await w.env.client.get(url)).status_code == 401
    unknown = await w.env.client.get(HISTORY.format(uuid4()), headers=w.worker_headers)
    assert unknown.status_code == 404 and error_code(unknown) == "PATIENT_NOT_FOUND"


async def test_history_requires_admission_read(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    child, _ = await admitted(w)
    await allow_otp(
        w, user=w.other.id, permissions=["patients.read", "otp.exits.read"], code="exits_only"
    )
    exits_only = await login(w.env, w.other.email)
    response = await w.env.client.get(HISTORY.format(child["id"]), headers=exits_only)
    assert response.status_code == 403


# Guidance -----------------------------------------------------------------------------------


async def test_guidance_returns_listed_values_verbatim_without_patient_input(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    exit_guidance = await w.env.client.get(f"{GUIDANCE}/exit", headers=w.worker_headers)
    assert exit_guidance.status_code == 200, exit_guidance.text
    body = exit_guidance.json()
    assert body["topic"] == "exit" and body["component_code"] == "outpatient_care"
    assert body["rule_set_code"] == "ng_fmoh_cmam_2010"
    assert body["rule_set_status"] == "provisional"
    assert "not applied to this child" in body["note"]
    assert [value["rule_key"] for value in body["values"]] == EXIT_KEYS
    muac = next(v for v in body["values"] if v["rule_key"] == "otp.discharge.muac_above_mm")
    assert muac["value_type"] == "comparison" and muac["unit"] == "mm"
    assert muac["value"] == {"operator": ">", "value": 125}
    assert muac["source_reference"] == "2010 guideline, Table 4.16, p.48 [PDF 39]"
    assert set(muac) == {
        "rule_key",
        "value_type",
        "value",
        "unit",
        "status",
        "source_reference",
        "notes",
    }

    readmission = (
        await w.env.client.get(f"{GUIDANCE}/readmission", headers=w.worker_headers)
    ).json()
    assert [value["rule_key"] for value in readmission["values"]] == READMISSION_KEYS

    schema = (await w.env.client.get("/openapi.json")).json()
    for topic in ("exit", "readmission"):
        operation = schema["paths"][f"{GUIDANCE}/{topic}"]["get"]
        assert not operation.get("parameters")
    # Guidance writes no audit events and reads no patient.
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(
            text("SELECT count(*) FROM audit_events WHERE event_code LIKE 'CLINICAL%'")
        )


async def test_guidance_permissions(world):
    w = world
    assert (await w.env.client.get(f"{GUIDANCE}/exit")).status_code == 401
    await allow_otp(w, permissions=OTP_PERMISSIONS + ["patients.read"])
    # otp.admissions.read (held at a site) is enough for readmission guidance, not for exit.
    assert (
        await w.env.client.get(f"{GUIDANCE}/readmission", headers=w.worker_headers)
    ).status_code == 200
    denied = await w.env.client.get(f"{GUIDANCE}/exit", headers=w.worker_headers)
    assert denied.status_code == 403
    await allow_otp(w, user=w.other.id, node="bf", permissions=["otp.exits.read"], code="far")
    remote = await login(w.env, w.other.email)
    assert (await w.env.client.get(f"{GUIDANCE}/exit", headers=remote)).status_code == 200
    assert (await w.env.client.get(f"{GUIDANCE}/readmission", headers=remote)).status_code == 403


async def test_guidance_is_empty_when_no_rule_set_is_in_force(world):
    w = world
    await allow_otp(w, permissions=EXIT_ALL)
    async with w.env.database.engine.begin() as connection:
        await connection.execute(
            text("UPDATE clinical_rule_sets SET status = 'retired', retired_at = now()")
        )
    for topic in ("exit", "readmission"):
        body = (await w.env.client.get(f"{GUIDANCE}/{topic}", headers=w.worker_headers)).json()
        assert body["values"] == []
        assert body["rule_set_code"] is None and body["rule_set_status"] is None
    # Exits and admissions never depend on guidance.
    child, first = await exited(w)
    await readmit(w, child, admission_date="2025-05-05", previous_otp_admission_id=first["id"])
