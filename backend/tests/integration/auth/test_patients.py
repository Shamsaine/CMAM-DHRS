import asyncio
import importlib.util
import json
import logging
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from test_locations import grant, login, role
from test_locations import world as world

from cmam_dhrs.modules.access.models import Permission, RolePermission
from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.auth.models import UserAccount
from cmam_dhrs.modules.patients.models import Caregiver, Patient, PatientCaregiver
from cmam_dhrs.modules.patients.normalization import normalize_name
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.shared.datetime import utc_now

pytestmark = pytest.mark.integration
API = "/api/v1/patients"


async def req(w, method, path="", expected=200, headers=None, **kwargs):
    response = await w.env.client.request(
        method, API + path, headers=headers or w.headers, **kwargs
    )
    assert response.status_code == expected, response.text
    return response.json()


def body(w, node="af", **changes):
    return {
        "first_name": "Amina",
        "last_name": "Bello",
        "registration_location_id": w.nodes[node]["id"],
        **changes,
    }


def caregiver(**changes):
    return {
        "first_name": "Care",
        "last_name": "Person",
        "phone_number": "+44 (20) 1234-5678",
        **changes,
    }


async def create(w, node="af", headers=None, expected=201, **changes):
    return await req(w, "POST", expected=expected, headers=headers, json=body(w, node, **changes))


async def audit_rows(w, code=None):
    async with w.env.database.session_factory() as db, db.begin():
        query = select(AuditEvent).order_by(AuditEvent.id)
        if code:
            query = query.where(AuditEvent.event_code == code)
        return list(await db.scalars(query))


async def patient_scope(w, permissions=None, node="a", code="patient_worker"):
    await role(w, code, permissions or ["patients.read", "patients.create", "patients.update"])
    return await grant(w, code=code, node=node)


async def state(w):
    async with w.env.database.session_factory() as db, db.begin():
        result = {}
        for model in [Patient, Caregiver, PatientCaregiver, AuditEvent]:
            rows = (await db.execute(select(model.__table__).order_by(model.id))).mappings().all()
            result[model.__tablename__] = [dict(row) for row in rows]
        return result


async def test_patient_seed_and_system_reference_protection(world):
    w = world
    response = await w.env.client.get("/api/v1/reference-data/sets/sex/values", headers=w.headers)
    assert response.status_code == 200
    assert {item["code"] for item in response.json()["items"]} == {"male", "female"}
    for item in response.json()["items"]:
        assert "PROVISIONAL" in item["description"] and "CURRENT NATIONAL" in item["description"]
    for method, path, payload in [
        ("PATCH", "/sets/sex", {"name": "Changed"}),
        ("POST", "/sets/sex/deactivate", None),
        ("POST", "/sets/sex/values", {"code": "invented", "label": "Invented"}),
    ]:
        denied = await w.env.client.request(
            method, "/api/v1/reference-data" + path, headers=w.headers, json=payload
        )
        assert denied.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(select(func.count()).select_from(Permission)) == len(PERMISSIONS) == 53
        )
        assert await db.scalar(select(func.count()).select_from(RolePermission)) == 53
        assert await db.scalar(select(func.count()).select_from(ReferenceSet)) == 27
        assert await db.scalar(select(func.count()).select_from(ReferenceValue)) == 100


async def test_patient_registration_unicode_provenance_caregiver_and_safe_audit(world):
    w = world
    first = "\u00c9ka O'Neil-\u014c\u1e63un"
    patient = await create(
        w,
        first_name="  " + first + "  ",
        middle_name="Mary  Jane",
        last_name="\u674e \u660e",
        sex_code="female",
        date_of_birth="2020-02-29",
        primary_caregiver=caregiver(),
    )
    assert patient["first_name"] == first
    assert patient["middle_name"] == "Mary  Jane"
    assert patient["date_of_birth"] == "2020-02-29"
    assert patient["sex"]["code"] == "female"
    assert patient["registered_by_user_id"] == str(w.admin.id)
    assert patient["registration_location"]["id"] == w.nodes["af"]["id"]
    assert set(patient["registration_location"]) == {"id", "type", "name", "code"}
    assert len(patient["caregivers"]) == 1 and patient["caregivers"][0]["is_primary_contact"]
    assert "normalized" not in json.dumps(patient)
    async with w.env.database.session_factory() as db, db.begin():
        item = await db.get(Patient, UUID(patient["id"]))
        assert item.first_name_normalized == normalize_name(first)
        assert item.middle_name_normalized == "mary jane"
        contact = await db.get(Caregiver, UUID(patient["caregivers"][0]["caregiver"]["id"]))
        assert contact.phone_normalized == "+442012345678"
    recorded = [
        event
        for event in await audit_rows(w)
        if event.event_code.startswith(("PATIENT.", "CAREGIVER."))
    ]
    assert {event.event_code for event in recorded} == {
        "PATIENT.CREATED",
        "CAREGIVER.CREATED",
        "PATIENT.CAREGIVER_LINKED",
        "PATIENT.PRIMARY_CAREGIVER_CHANGED",
    }
    assert all(
        event.actor_user_id == w.admin.id and event.source == "api" and event.request_id
        for event in recorded
    )
    assert all(str(event.location_id) == w.nodes["af"]["id"] for event in recorded)
    details = json.dumps([event.details for event in recorded], ensure_ascii=False)
    assert all(
        secret not in details for secret in [first, "Mary  Jane", "2020-02-29", "+44", "Person"]
    )


async def test_patient_update_noop_clearable_fields_and_immutable_provenance(world):
    w = world
    p = await create(w)
    assert p["sex"] is None and p["date_of_birth"] is None and p["caregivers"] == []
    changed = await req(
        w,
        "PATCH",
        "/" + p["id"],
        json={
            "first_name": "Changed",
            "middle_name": "Middle",
            "last_name": "Family",
            "date_of_birth": "2020-02-29",
            "sex_code": "male",
        },
    )
    assert changed["sex"]["code"] == "male"
    events = await audit_rows(w, EventCode.PATIENT_UPDATED)
    assert len(events) == 1
    assert events[0].details == {
        "changed_fields": [
            "date_of_birth",
            "first_name",
            "last_name",
            "middle_name",
            "sex_reference_value_id",
        ]
    }
    for patch in [{}, {"first_name": "Changed", "sex_code": "male", "date_of_birth": "2020-02-29"}]:
        same = await req(w, "PATCH", "/" + p["id"], json=patch)
        assert same["updated_at"] == changed["updated_at"]
    assert len(await audit_rows(w, EventCode.PATIENT_UPDATED)) == 1
    cleared = await req(
        w,
        "PATCH",
        "/" + p["id"],
        json={"middle_name": None, "sex_code": None, "date_of_birth": None},
    )
    assert all(cleared[field] is None for field in ["middle_name", "sex", "date_of_birth"])
    for field in [
        "id",
        "registration_location_id",
        "registered_by_user_id",
        "sex_reference_value_id",
        "first_name_normalized",
        "age_months",
    ]:
        await req(w, "PATCH", "/" + p["id"], 422, json={field: str(uuid4())})
    await req(w, "DELETE", "/" + p["id"], 405)


async def test_patient_scope_search_counts_direct_uuid_and_creation(world):
    w = world
    await patient_scope(w)
    a = await create(w, headers=w.worker_headers, first_name="Visible")
    b = await create(w, "bf", first_name="Hidden", primary_caregiver=caregiver())
    result = await req(w, "GET", headers=w.worker_headers, params={"page_size": 1})
    assert result["total"] == 1 and result["items"][0]["id"] == a["id"]
    for filters in [
        {"q": "Hidden"},
        {"first_name": "Hidden"},
        {"registration_location_id": w.nodes["bf"]["id"]},
    ]:
        hidden = await req(w, "GET", headers=w.worker_headers, params=filters)
        assert hidden["items"] == [] and hidden["total"] == 0
    cg = b["caregivers"][0]["caregiver"]["id"]
    for method, path, payload in [
        ("GET", "/" + b["id"], None),
        ("PATCH", "/" + b["id"], {"first_name": "Altered"}),
        ("GET", "/" + b["id"] + "/caregivers", None),
        ("POST", "/" + b["id"] + "/caregivers", caregiver()),
        ("PATCH", "/" + b["id"] + "/caregivers/" + cg, {"first_name": "Altered"}),
        ("POST", "/" + b["id"] + "/caregivers/" + cg + "/end", {"reason": "Ended"}),
        ("POST", "/" + b["id"] + "/caregivers/" + cg + "/make-primary", None),
    ]:
        denied = await req(w, method, path, 404, w.worker_headers, json=payload)
        assert denied["error"]["code"] == "PATIENT_NOT_FOUND"
    await create(w, "bf", headers=w.worker_headers, expected=403, first_name="Denied")
    await req(w, "PATCH", "/" + a["id"], headers=w.worker_headers, json={"first_name": "Updated"})
    assert (await req(w, "GET"))["total"] == 2
    assert (await req(w, "GET", "/" + b["id"]))["id"] == b["id"]
    await req(w, "GET", params={"page_size": 101}, expected=422)
    # Registration at state/community is legitimate provenance, never facility-only.
    await create(w, "a", headers=w.worker_headers, first_name="State")
    await create(w, "ac", headers=w.worker_headers, first_name="Community")


async def test_read_only_and_immediate_revocation(world):
    w = world
    p = await create(w)
    assignment = await patient_scope(w, ["patients.read"])
    await req(w, "GET", "/" + p["id"], headers=w.worker_headers)
    await req(w, "PATCH", "/" + p["id"], 403, w.worker_headers, json={"first_name": "Denied"})
    await create(w, headers=w.worker_headers, expected=403)
    response = await w.env.client.post(
        "/api/v1/access/location-assignments/" + assignment["id"] + "/revoke",
        headers=w.headers,
        json={"reason": "End scope"},
    )
    assert response.status_code == 200
    w.worker_headers = await login(w.env, w.worker.email)
    await req(w, "GET", "/" + p["id"], 403, w.worker_headers)


async def test_inactive_location_unknown_and_wrong_set_sex(world):
    w = world
    inactive = await w.env.client.post(
        "/api/v1/locations/" + w.nodes["af"]["id"] + "/deactivate", headers=w.headers
    )
    assert inactive.status_code == 200
    await create(w, expected=409)
    await req(w, "POST", "/duplicate-check", 409, json=body(w))
    unknown = await create(w, "afw", expected=400, sex_code="unknown")
    assert unknown["error"]["code"] == "PATIENT_SEX_INVALID"
    async with w.env.database.session_factory() as db, db.begin():
        parent = ReferenceSet(code="unrelated", name="Synthetic")
        db.add(parent)
        await db.flush()
        wrong = ReferenceValue(reference_set_id=parent.id, code="wrong", label="Synthetic")
        db.add(wrong)
        await db.flush()
        wrong_id = str(wrong.id)
    await create(w, "afw", expected=400, sex_code="wrong")
    await create(w, "afw", expected=422, sex_reference_value_id=wrong_id)
    await create(w, "afw", expected=422, date_of_birth=str(utc_now().date() + timedelta(days=1)))
    for sex in ["male", "female"]:
        await create(w, "afw", first_name=sex, sex_code=sex)


@pytest.mark.parametrize(
    ("changes", "level", "reason"),
    [
        ({}, "strong", "same_date_of_birth"),
        ({"first_name": "  AMINA ", "last_name": " BELLO  "}, "strong", "same_first_name"),
        ({"sex_code": "male"}, "strong", "different_sex"),
        ({"sex_code": None}, "strong", "same_date_of_birth"),
        ({"date_of_birth": "2021-01-01", "caregiver": None}, "possible", "same_last_name"),
        ({"date_of_birth": None, "caregiver": None}, "possible", "same_first_name"),
        ({"date_of_birth": None}, "strong", "same_caregiver_phone"),
        ({"last_name": "Other", "caregiver": None}, "possible", "same_date_of_birth"),
        ({"last_name": "Other", "date_of_birth": None}, "possible", "same_caregiver_phone"),
        ({"first_name": "Other", "last_name": "Different", "caregiver": None}, None, None),
        ({"first_name": "Other", "last_name": "Different", "date_of_birth": None}, None, None),
        ({"last_name": "Other", "date_of_birth": None, "caregiver": None}, None, None),
    ],
)
async def test_duplicate_rule_matrix(world, changes, level, reason):
    w = world
    p = await create(
        w, sex_code="female", date_of_birth="2020-02-29", primary_caregiver=caregiver()
    )
    check = body(w, sex_code="female", date_of_birth="2020-02-29", caregiver=caregiver())
    check.update(changes)
    result = await req(w, "POST", "/duplicate-check", json=check)
    if level is None:
        assert result["candidates"] == []
    else:
        assert len(result["candidates"]) == 1
        match = result["candidates"][0]
        assert match["patient"]["id"] == p["id"]
        assert match["match_level"] == level and reason in match["reasons"]
        if changes.get("sex_code", "female") == "female":
            assert "same_sex" in match["reasons"]


async def test_duplicate_privacy_and_create_only_permission(world):
    w = world
    await create(w, "bf", date_of_birth="2020-02-29")
    await patient_scope(w)
    result = await req(
        w,
        "POST",
        "/duplicate-check",
        headers=w.worker_headers,
        json=body(w, date_of_birth="2020-02-29"),
    )
    assert result == {"candidates": [], "has_more": False}
    visible = await create(w, headers=w.worker_headers, date_of_birth="2020-02-29")
    conflict = await create(w, headers=w.worker_headers, expected=409, date_of_birth="2020-02-29")
    assert [c["patient"]["id"] for c in conflict["error"]["details"]["candidates"]] == [
        visible["id"]
    ]
    await role(w, "create_only", ["patients.create"])
    await grant(w, code="create_only", node="a", user=w.other.id)
    from test_locations import login

    other_headers = await login(w.env, w.other.email)
    result = await req(w, "POST", "/duplicate-check", headers=other_headers, json=body(w))
    assert result["candidates"] == []
    await create(
        w, headers=other_headers
    )  # no hidden-identity existence leak or implied read grant


@pytest.mark.parametrize("dob", [None, "2020-02-29"])
async def test_create_rechecks_duplicates_confirmation_audited_and_no_merge(world, dob):
    w = world
    old = await create(w, date_of_birth=dob)
    conflict = await create(w, expected=409, date_of_birth=dob)
    assert conflict["error"]["code"] == "PATIENT_DUPLICATE_REVIEW_REQUIRED"
    new = await create(
        w,
        date_of_birth=dob,
        duplicate_review_confirmed=True,
        duplicate_review_note="private-review-text",
    )
    assert new["id"] != old["id"]
    assert await req(w, "GET", "/" + old["id"]) == old
    event = (await audit_rows(w, EventCode.DUPLICATE_REVIEW_CONFIRMED))[0]
    assert event.details["candidate_ids"] == [old["id"]] and event.details["review_confirmed"]
    assert "private-review-text" not in json.dumps(event.details)


async def test_search_normalization_filters_and_literal_wildcards(world):
    w = world
    p = await create(
        w,
        first_name="\uff21\uff2d\uff29\uff2e\uff21  Mary",
        last_name="O'Neil",
        middle_name="\u00c9ka",
        sex_code="female",
        date_of_birth="2020-02-29",
    )
    for filters in [
        {"q": "amina   mary o'neil"},
        {"q": "\u00e9ka"},
        {"first_name": "AMINA Mary"},
        {
            "last_name": "o'neil",
            "sex_code": "female",
            "date_of_birth": "2020-02-29",
            "registration_location_id": w.nodes["af"]["id"],
        },
    ]:
        result = await req(w, "GET", params=filters)
        assert result["total"] == 1 and result["items"][0]["id"] == p["id"]
    assert (await req(w, "GET", params={"q": "%_"}))["total"] == 0
    assert (await req(w, "GET", params={"sex_code": "male"}))["total"] == 0
    await req(w, "GET", expected=400, params={"sex_code": "wrong"})


async def test_caregiver_lifecycle_primary_history_explicit_reuse_and_no_auto_merge(world):
    w = world
    p = await create(w, primary_caregiver=caregiver())
    first = p["caregivers"][0]
    first_id = first["caregiver"]["id"]
    second = await req(
        w,
        "POST",
        "/" + p["id"] + "/caregivers",
        201,
        json={**caregiver(first_name="Second"), "is_primary_contact": True},
    )
    second_id = second["caregiver"]["id"]
    assert second_id != first_id  # shared phone never implies shared identity
    assert (await req(w, "GET", "/" + p["id"] + "/caregivers"))["total"] == 2
    primary = await req(w, "POST", "/" + p["id"] + "/caregivers/" + first_id + "/make-primary")
    assert primary["is_primary_contact"]
    count = len(await audit_rows(w, EventCode.PRIMARY_CAREGIVER_CHANGED))
    await req(w, "POST", "/" + p["id"] + "/caregivers/" + first_id + "/make-primary")
    assert len(await audit_rows(w, EventCode.PRIMARY_CAREGIVER_CHANGED)) == count
    edited = await req(
        w,
        "PATCH",
        "/" + p["id"] + "/caregivers/" + first_id,
        json={
            "phone_number": "+1 202-555-0100",
            "middle_name": "\u00c9ka",
            "first_name": "Edited",
        },
    )
    assert edited["caregiver"]["phone_number"] == "+1 202-555-0100"
    update_events = await audit_rows(w, EventCode.CAREGIVER_UPDATED)
    assert update_events[0].details == {
        "changed_fields": ["first_name", "middle_name", "phone_number"]
    }
    await req(w, "PATCH", "/" + p["id"] + "/caregivers/" + first_id, json={"first_name": "Edited"})
    assert len(await audit_rows(w, EventCode.CAREGIVER_UPDATED)) == 1
    await req(w, "POST", "/" + p["id"] + "/caregivers/link", 409, json={"caregiver_id": first_id})
    ended = await req(
        w,
        "POST",
        "/" + p["id"] + "/caregivers/" + first_id + "/end",
        json={"reason": "Synthetic private reason"},
    )
    assert ended["ended_at"] and ended["ended_by_user_id"] == str(w.admin.id)
    active = await req(w, "GET", "/" + p["id"] + "/caregivers")
    assert active["total"] == 1 and not active["items"][0]["is_primary_contact"]
    history = await req(w, "GET", "/" + p["id"] + "/caregivers", params={"include_ended": True})
    assert history["total"] == 2 and history["items"][0]["end_reason"] == "Synthetic private reason"
    for method, suffix, payload in [
        ("PATCH", "", {"last_name": "Denied"}),
        ("POST", "/make-primary", None),
        ("POST", "/end", {"reason": "Again"}),
    ]:
        await req(w, method, "/" + p["id"] + "/caregivers/" + first_id + suffix, 409, json=payload)
    relink = await req(
        w, "POST", "/" + p["id"] + "/caregivers/link", 201, json={"caregiver_id": first_id}
    )
    assert relink["id"] != first["id"]
    assert (await req(w, "GET", "/" + p["id"] + "/caregivers", params={"include_ended": True}))[
        "total"
    ] == 3
    assert "Synthetic private reason" not in json.dumps(
        [event.details for event in await audit_rows(w)]
    )
    await req(w, "DELETE", "/" + p["id"] + "/caregivers/" + first_id, 405)
    assert (await w.env.client.get("/api/v1/caregivers", headers=w.headers)).status_code == 404


async def test_shared_caregiver_cross_scope_update_and_explicit_visibility(world):
    w = world
    await patient_scope(w)
    a = await create(w, first_name="Alpha", primary_caregiver=caregiver())
    b = await create(
        w,
        "bf",
        first_name="Beta",
        last_name="Distinct",
        primary_caregiver=caregiver(first_name="Hidden"),
    )
    cg = a["caregivers"][0]["caregiver"]["id"]
    hidden_cg = b["caregivers"][0]["caregiver"]["id"]
    denied = await req(
        w,
        "POST",
        "/" + a["id"] + "/caregivers/link",
        404,
        w.worker_headers,
        json={"caregiver_id": hidden_cg},
    )
    assert denied["error"]["code"] == "CAREGIVER_NOT_FOUND"
    await req(
        w,
        "PATCH",
        "/" + a["id"] + "/caregivers/" + hidden_cg,
        404,
        w.worker_headers,
        json={"first_name": "Denied"},
    )
    await req(w, "POST", "/" + b["id"] + "/caregivers/link", 201, json={"caregiver_id": cg})
    denied = await req(
        w,
        "PATCH",
        "/" + a["id"] + "/caregivers/" + cg,
        403,
        w.worker_headers,
        json={"first_name": "Denied"},
    )
    assert denied["error"]["code"] == "CAREGIVER_CROSS_SCOPE_UPDATE_DENIED"
    assert b["id"] not in json.dumps(denied)
    await req(w, "PATCH", "/" + a["id"] + "/caregivers/" + cg, json={"first_name": "Global edit"})
    # Authority over every active relationship allows editing without global permission.
    second_grant = await grant(w, code="patient_worker", node="b")
    await req(
        w,
        "PATCH",
        "/" + a["id"] + "/caregivers/" + cg,
        headers=w.worker_headers,
        json={"first_name": "Both scopes"},
    )
    revoked = await w.env.client.post(
        "/api/v1/access/location-assignments/" + second_grant["id"] + "/revoke",
        headers=w.headers,
        json={"reason": "End second scope"},
    )
    assert revoked.status_code == 200
    await req(w, "POST", "/" + b["id"] + "/caregivers/" + cg + "/end", json={"reason": "Ended"})
    await req(
        w,
        "PATCH",
        "/" + a["id"] + "/caregivers/" + cg,
        headers=w.worker_headers,
        json={"first_name": "Only active scope"},
    )
    sibling = await create(w, first_name="Sibling")
    linked = await req(
        w,
        "POST",
        "/" + sibling["id"] + "/caregivers/link",
        201,
        w.worker_headers,
        json={"caregiver_id": cg},
    )
    assert linked["caregiver"]["id"] == cg
    # The data is shared only by explicit UUID linking, never by phone/name matching.
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Caregiver)) == 2


async def test_bounded_duplicate_candidates_and_confirmation_audit(world):
    w = world
    async with w.env.database.session_factory() as db, db.begin():
        for i in range(28):
            db.add(
                Patient(
                    first_name="Crowded",
                    last_name="Identity",
                    first_name_normalized="crowded",
                    last_name_normalized="identity",
                    registered_by_user_id=w.admin.id,
                    registration_location_id=UUID(w.nodes["af"]["id"]),
                    date_of_birth=date(2020, 1, 1) if i < 2 else None,
                )
            )
    result = await req(
        w,
        "POST",
        "/duplicate-check",
        json=body(w, first_name="Crowded", last_name="Identity", date_of_birth="2020-01-01"),
    )
    assert len(result["candidates"]) == 25 and result["has_more"]
    assert [item["match_level"] for item in result["candidates"][:2]] == ["strong", "strong"]
    await create(w, first_name="Crowded", last_name="Identity", duplicate_review_confirmed=True)
    event = (await audit_rows(w, EventCode.DUPLICATE_REVIEW_CONFIRMED))[0]
    assert len(event.details["candidate_ids"]) == 25 and event.details["candidates_truncated"]


@pytest.mark.parametrize(
    "target", ["create", "patient", "add", "caregiver", "link", "end", "primary"]
)
async def test_audit_failure_rolls_back_every_patient_workflow(world, monkeypatch, target):
    w = world
    a = await create(w, primary_caregiver=caregiver())
    b = await create(w, first_name="Sibling")
    second = await req(
        w, "POST", "/" + a["id"] + "/caregivers", 201, json=caregiver(first_name="Second")
    )
    cg = a["caregivers"][0]["caregiver"]["id"]
    second_id = second["caregiver"]["id"]
    before = await state(w)
    original = AuditService.record_event
    code = {
        "create": EventCode.CAREGIVER_LINKED,
        "patient": EventCode.PATIENT_UPDATED,
        "add": EventCode.CAREGIVER_LINKED,
        "caregiver": EventCode.CAREGIVER_UPDATED,
        "link": EventCode.CAREGIVER_LINKED,
        "end": EventCode.CAREGIVER_ENDED,
        "primary": EventCode.PRIMARY_CAREGIVER_CHANGED,
    }[target]

    async def fail(self, event_code, **kwargs):
        if event_code == code:
            kwargs["actor_user_id"] = uuid4()  # actual FK failure after protected changes flush
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail)
    method, path, payload = {
        "create": (
            "POST",
            "",
            body(w, first_name="New", last_name="Distinct", primary_caregiver=caregiver()),
        ),
        "patient": ("PATCH", "/" + a["id"], {"first_name": "Changed"}),
        "add": ("POST", "/" + a["id"] + "/caregivers", caregiver(first_name="Added")),
        "caregiver": (
            "PATCH",
            "/" + a["id"] + "/caregivers/" + cg,
            {"phone_number": "+1 202-555-0100"},
        ),
        "link": ("POST", "/" + b["id"] + "/caregivers/link", {"caregiver_id": cg}),
        "end": ("POST", "/" + a["id"] + "/caregivers/" + cg + "/end", {"reason": "Ended"}),
        "primary": ("POST", "/" + a["id"] + "/caregivers/" + second_id + "/make-primary", None),
    }[target]
    await req(w, method, path, 500, json=payload)
    assert await state(w) == before


async def test_concurrent_registration_rechecks_after_identity_lock(world):
    w = world
    await patient_scope(w)
    responses = await asyncio.gather(
        *[
            w.env.client.post(API, headers=headers, json=body(w, date_of_birth="2020-02-29"))
            for headers in [w.headers, w.worker_headers]
        ]
    )
    assert sorted(r.status_code for r in responses) == [201, 409]
    assert (await req(w, "GET"))["total"] == 1
    assert len(await audit_rows(w, EventCode.PATIENT_CREATED)) == 1


async def test_concurrent_duplicate_links_primary_changes_and_end(world):
    w = world
    await patient_scope(w)
    a = await create(w, primary_caregiver=caregiver())
    b = await create(w, first_name="Sibling")
    cg = a["caregivers"][0]["caregiver"]["id"]
    responses = await asyncio.gather(
        *[
            w.env.client.post(
                API + "/" + b["id"] + "/caregivers/link", headers=headers, json={"caregiver_id": cg}
            )
            for headers in [w.headers, w.worker_headers]
        ]
    )
    assert sorted(r.status_code for r in responses) == [201, 409]
    second = await req(
        w, "POST", "/" + b["id"] + "/caregivers", 201, json=caregiver(first_name="Second")
    )
    cg2 = second["caregiver"]["id"]
    results = await asyncio.gather(
        *[
            w.env.client.post(
                API + "/" + b["id"] + "/caregivers/" + target + "/make-primary", headers=headers
            )
            for target, headers in [(cg, w.headers), (cg2, w.worker_headers)]
        ]
    )
    assert [r.status_code for r in results] == [200, 200]
    active = await req(w, "GET", "/" + b["id"] + "/caregivers")
    assert sum(row["is_primary_contact"] for row in active["items"]) == 1
    results = await asyncio.gather(
        w.env.client.post(
            API + "/" + b["id"] + "/caregivers/" + cg2 + "/end",
            headers=w.headers,
            json={"reason": "Ended"},
        ),
        w.env.client.post(
            API + "/" + b["id"] + "/caregivers/" + cg2 + "/make-primary", headers=w.worker_headers
        ),
    )
    assert results[0].status_code == 200 and results[1].status_code in {200, 409}
    active = await req(w, "GET", "/" + b["id"] + "/caregivers")
    assert all(row["caregiver"]["id"] != cg2 for row in active["items"])


@pytest.mark.parametrize(
    "violation",
    [
        "patient_blank",
        "caregiver_blank",
        "dob_future",
        "location_fk",
        "actor_fk",
        "sex_fk",
        "patient_fk",
        "caregiver_fk",
        "link_actor_fk",
        "active_pair",
        "active_primary",
        "end_consistency",
        "end_order",
        "delete_patient",
        "delete_caregiver",
        "delete_sex",
    ],
)
async def test_patient_database_constraints(world, violation):
    w = world
    a = await create(w, sex_code="male", primary_caregiver=caregiver())
    cg = a["caregivers"][0]["caregiver"]["id"]
    link_id = a["caregivers"][0]["id"]
    async with w.env.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            async with db.begin():
                if violation == "patient_blank":
                    (await db.get(Patient, UUID(a["id"]))).first_name = " "
                elif violation == "caregiver_blank":
                    (await db.get(Caregiver, UUID(cg))).last_name = ""
                elif violation == "dob_future":
                    (await db.get(Patient, UUID(a["id"]))).date_of_birth = (
                        utc_now().date() + timedelta(days=1)
                    )
                elif violation in {"location_fk", "actor_fk", "sex_fk"}:
                    field = {
                        "location_fk": "registration_location_id",
                        "actor_fk": "registered_by_user_id",
                        "sex_fk": "sex_reference_value_id",
                    }[violation]
                    setattr(await db.get(Patient, UUID(a["id"])), field, uuid4())
                elif violation in {"patient_fk", "caregiver_fk", "link_actor_fk"}:
                    field = {
                        "patient_fk": "patient_id",
                        "caregiver_fk": "caregiver_id",
                        "link_actor_fk": "linked_by_user_id",
                    }[violation]
                    setattr(await db.get(PatientCaregiver, UUID(link_id)), field, uuid4())
                elif violation in {"active_pair", "active_primary"}:
                    cg_id = UUID(cg)
                    if violation == "active_primary":
                        other = Caregiver(
                            first_name="Other",
                            last_name="Contact",
                            first_name_normalized="other",
                            last_name_normalized="contact",
                        )
                        db.add(other)
                        await db.flush()
                        cg_id = other.id
                    db.add(
                        PatientCaregiver(
                            patient_id=UUID(a["id"]),
                            caregiver_id=cg_id,
                            linked_by_user_id=w.admin.id,
                            is_primary_contact=violation == "active_primary",
                        )
                    )
                elif violation == "end_consistency":
                    (await db.get(PatientCaregiver, UUID(link_id))).ended_at = utc_now()
                elif violation == "end_order":
                    link = await db.get(PatientCaregiver, UUID(link_id))
                    link.ended_at = link.linked_at - timedelta(seconds=1)
                    link.ended_by_user_id = w.admin.id
                    link.end_reason = "Ended"
                else:
                    model, identifier = {
                        "delete_patient": (Patient, a["id"]),
                        "delete_caregiver": (Caregiver, cg),
                        "delete_sex": (ReferenceValue, a["sex"]["id"]),
                    }[violation]
                    await db.delete(await db.get(model, UUID(identifier)))
                await db.flush()


def stage6_migration():
    spec = importlib.util.spec_from_file_location(
        "stage6_migration", Path("alembic/versions/6f04c13a9e28_shared_cmam_patient_identity.py")
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def test_stage6_migration_roundtrip_preserves_prior_data_and_audits(world):
    w = world
    migration = stage6_migration()
    assert migration.down_revision == "5e93b02f8d17"
    await create(w, sex_code="female", primary_caregiver=caregiver())
    audit_ids = {row.id for row in await audit_rows(w)}
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_required_data)
        await connection.run_sync(migration.seed_required_data)
    await w.env.migrate("5e93b02f8d17", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.get(UserAccount, w.admin.id)
        assert await db.scalar(select(func.count()).select_from(Permission)) == 15
        assert await db.scalar(select(func.count()).select_from(ReferenceSet)) == 0
        assert {row.id for row in await db.scalars(select(AuditEvent))} == audit_ids
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == 53
        assert await db.scalar(select(func.count()).select_from(RolePermission)) == 53
        assert await db.scalar(select(func.count()).select_from(Patient)) == 0
        assert await db.scalar(select(func.count()).select_from(ReferenceValue)) == 100
        assert {row.id for row in await db.scalars(select(AuditEvent))} == audit_ids
    async with w.env.database.engine.begin() as connection:

        def check(sync):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync
            command.check(config)
            inspector = inspect(sync)
            assert len(inspector.get_indexes("patients")) == 6
            assert len(inspector.get_indexes("caregivers")) == 3
            assert len(inspector.get_indexes("patient_caregivers")) == 4

        await connection.run_sync(check)


async def test_controlled_sex_seed_refuses_existing_custom_dictionary(world):
    w = world
    await w.env.migrate("5e93b02f8d17", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        custom = ReferenceSet(code="sex", name="Existing user list", is_system=False)
        db.add(custom)
        await db.flush()
        custom_id = custom.id
    with pytest.raises(RuntimeError, match="conflicts with existing data"):
        await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        saved = await db.get(ReferenceSet, custom_id)
        assert saved.name == "Existing user list" and not saved.is_system
        assert await db.scalar(select(func.count()).select_from(Permission)) == 15
        assert not await db.scalar(text("SELECT to_regclass('patients')"))


async def test_patient_phi_not_logged_or_stored_in_audit_details(world, monkeypatch):
    w = world
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if handler.formatter.__class__.__name__ == "JsonFormatter":
            monkeypatch.setattr(handler, "stream", stream)
    secrets = [
        "PrivateChildMarker",
        "PrivateFamilyMarker",
        "PrivateCareMarker",
        "+44 123456789",
        "PrivateEndReason",
    ]
    p = await create(
        w,
        first_name=secrets[0],
        last_name=secrets[1],
        primary_caregiver=caregiver(first_name=secrets[2], phone_number=secrets[3]),
    )
    cg = p["caregivers"][0]["caregiver"]["id"]
    await req(w, "GET", params={"q": secrets[0]})
    invalid = await req(w, "PATCH", "/" + p["id"], 422, json={"unexpected": secrets[0]})
    assert secrets[0] not in json.dumps(invalid)
    await req(w, "POST", "/" + p["id"] + "/caregivers/" + cg + "/end", json={"reason": secrets[4]})
    captured = stream.getvalue()
    assert "HTTP request completed" in captured
    assert all(value not in captured for value in secrets)
    details = json.dumps([row.details for row in await audit_rows(w)])
    assert all(value not in details for value in secrets)
