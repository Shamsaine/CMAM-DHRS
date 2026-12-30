"""Stage 14: governed clinical rule sets (reference data only; nothing applies them)."""

import asyncio
import importlib.util
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from test_locations import grant, login, request, role

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.clinical_rules.models import ClinicalRuleSet, ClinicalRuleValue
from cmam_dhrs.modules.clinical_rules.schemas import validate_rule_value

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
RULES = "/api/v1/clinical-rule-sets"
SEED = "ng_fmoh_cmam_2010"
# Every rule_key the Stage 14 brief asks to seed (null component = applies to all components).
BRIEF_KEYS = {
    "classification.sam.muac_below_mm": None,
    "classification.mam.muac_range_mm": None,
    "classification.sam.whz_below": None,
    "classification.mam.whz_range": None,
    "classification.oedema.grades": None,
    "otp.admission.oedema_grades_eligible": "outpatient_care",
    "otp.triage.refer_sc.oedema_grade": "outpatient_care",
    "otp.triage.refer_sc.marasmic_kwashiorkor": "outpatient_care",
    "otp.triage.refer_sc.age_below_months": "outpatient_care",
    "otp.triage.refer_sc.weight_below_kg_if_over_6_months": "outpatient_care",
    "otp.appetite_test.pass_min_fraction_of_sachet": "outpatient_care",
    "otp.complications.case_definitions": "outpatient_care",
    "otp.relapse.window_months": "outpatient_care",
    "otp.returned_defaulter.window_months": "outpatient_care",
    "otp.visit.interval_days": "outpatient_care",
    "otp.visit.biweekly_min_weight_gain_g_per_kg_week": "outpatient_care",
    "otp.progress.expected_weight_gain_range": "outpatient_care",
    "otp.absence.home_visit_after_consecutive": "outpatient_care",
    "otp.defaulter.consecutive_absences": "outpatient_care",
    "otp.home_visit.criteria": "outpatient_care",
    "otp.refer_sc.criteria": "outpatient_care",
    "otp.refer_sc.no_progress_weeks": "outpatient_care",
    "otp.non_recovered.weeks": "outpatient_care",
    "otp.missing_patient.transfer_days": "outpatient_care",
    "otp.discharge.recovered_criteria": "outpatient_care",
    "otp.discharge.rutf_sachets": "outpatient_care",
    "otp.rutf.ration_by_weight": "outpatient_care",
    "otp.rutf.max_sachets_per_day": "outpatient_care",
    "otp.rutf.sachet_weight_g": "outpatient_care",
    "otp.rutf.sachets_per_carton": "outpatient_care",
    "otp.registration_number.format": "outpatient_care",
    "reporting.deadline_day.facility_to_lga": None,
    "reporting.deadline_day.lga_to_state": None,
    "reporting.deadline_day.state_to_federal": None,
    "reporting.target.recovered_rate_min": None,
    "reporting.target.death_rate_max": None,
    "reporting.target.defaulter_rate_max": None,
    "otp.routine_medicines.schedule": "outpatient_care",
}


def stage14_migration():
    path = next(Path("alembic/versions").glob("5e7c2a91d4f3_*.py"))
    spec = importlib.util.spec_from_file_location("stage14_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def call(world, method, path, expected=200, headers=None, **kwargs):
    response = await world.env.client.request(
        method, path, headers=headers or world.headers, **kwargs
    )
    assert response.status_code == expected, response.text
    return response.json()


async def seed_set(world):
    page = await call(world, "GET", RULES, params={"family_code": "ng_fmoh_cmam"})
    (seeded,) = [item for item in page["items"] if item["code"] == SEED]
    return await call(world, "GET", f"{RULES}/{seeded['id']}")


async def global_role(world, code, permissions, user):
    await role(world, code, permissions, scope="global")
    await request(
        world.env,
        "POST",
        "/api/v1/access/global-assignments",
        world.headers,
        201,
        json={"user_id": str(user), "role_code": code},
    )


def draft_body(code, **changes):
    body = {
        "code": code,
        "family_code": "ng_fmoh_cmam",
        "name": "Draft " + code,
        "effective_from": "2027-01-01",
        "values": [
            {
                "component_code": "outpatient_care",
                "rule_key": "otp.admission.muac_mm",
                "value_type": "comparison",
                "value": {"operator": "<", "value": 115},
                "unit": "mm",
                "source_reference": "Draft source, p.1",
            }
        ],
    }
    body.update(changes)
    return body


async def approve_all(world, detail, headers=None):
    for value in detail["values"]:
        if value["status"] != "approved":
            await call(
                world,
                "POST",
                f"{RULES}/{detail['id']}/values/{value['rule_key']}/approve",
                headers=headers,
                json={"expected_updated_at": value["updated_at"]},
            )
    return await call(world, "GET", f"{RULES}/{detail['id']}", headers=headers)


async def test_seed_is_provisional_complete_and_filterable(world):
    w = world
    migration = stage14_migration()
    page = await call(w, "GET", RULES)
    assert page["total"] == 1
    summary = page["items"][0]
    assert (summary["code"], summary["status"], summary["effective_from"]) == (
        SEED,
        "provisional",
        "2010-08-01",
    )
    assert summary["approved_at"] is None and summary["effective_to"] is None
    assert summary["source_path"] == (
        "docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf"
    )
    assert summary["source_document"].startswith("Federal Ministry of Health Nigeria")
    detail = await seed_set(w)
    values = {v["rule_key"]: v for v in detail["values"]}
    # Stage 18 adds 14 values to the same set (53 + 14 = 67).
    assert len(values) == len(detail["values"]) == len(migration.RULE_VALUES) + 14 == 67
    assert {v["status"] for v in values.values()} == {"provisional"}
    for key, component in BRIEF_KEYS.items():
        assert values[key]["component_code"] == component, key
    assert {v["component_code"] for v in values.values()} == {None, "outpatient_care"}
    for value in values.values():
        validate_rule_value(value["value_type"], value["value"], value["unit"])
        assert value["source_reference"].startswith("2010 guideline, ")
        assert value["population"] is None
    assert values["classification.mam.muac_range_mm"]["value"] == {
        "min": 115,
        "max": 125,
        "min_inclusive": True,
        "max_inclusive": False,
    }
    assert values["classification.mam.whz_range"]["value"]["min_inclusive"] is False
    non_recovered = values["otp.non_recovered.weeks"]
    assert (non_recovered["value"], non_recovered["unit"]) == (12, "weeks")
    assert "four months" in non_recovered["notes"]
    assert values["otp.defaulter.consecutive_absences"]["value"] == 3
    assert values["otp.visit.interval_days"]["value"] == 7
    ration = values["otp.rutf.ration_by_weight"]["value"]
    for _, _, per_day, per_week in ration["rows"]:
        assert per_week == round(float(per_day) * 7 + 0.001)
    # Amoxicillin dosing is a recorded conflict, so no dose is seeded (decision register O11).
    assert not [key for key in values if "amoxicillin" in key]

    filtered = await call(
        w,
        "GET",
        f"{RULES}/{detail['id']}",
        params={"component_code": "outpatient_care", "rule_key_prefix": "otp.rutf."},
    )
    assert {v["rule_key"] for v in filtered["values"]} == {
        "otp.rutf.sachet_weight_g",
        "otp.rutf.ration_by_weight",
        "otp.rutf.max_sachets_per_day",
        "otp.rutf.sachets_per_carton",
        "otp.rutf.sachets_per_child_per_week",
    }
    # A component's values include the values that apply to every component (null).
    sfp = await call(
        w, "GET", f"{RULES}/{detail['id']}", params={"component_code": "supplementary_feeding"}
    )
    assert sfp["values"] and {v["component_code"] for v in sfp["values"]} == {None}
    bad_component = await w.env.client.get(
        f"{RULES}/{detail['id']}", headers=w.headers, params={"component_code": "otp"}
    )
    assert bad_component.status_code == 422
    # LIKE wildcards in the prefix are literal.
    for prefix in ("otp.rutf_", "%"):
        literal = await call(
            w, "GET", f"{RULES}/{detail['id']}", params={"rule_key_prefix": prefix}
        )
        assert literal["values"] == []
    value = values["otp.rutf.max_sachets_per_day"]
    single = await call(w, "GET", f"{RULES}/{detail['id']}/values/otp.rutf.max_sachets_per_day")
    assert single == value
    await call(w, "GET", f"{RULES}/{uuid4()}", 404)
    await call(w, "GET", f"{RULES}/{detail['id']}/values/otp.unknown.key", 404)
    await call(w, "GET", f"{RULES}/{detail['id']}/values/Bad%20Key", 422)
    assert (await call(w, "GET", RULES, params={"status": "approved"}))["total"] == 0


async def test_draft_clone_sfp_values_edit_approve_overlap_and_retire(world):
    w = world
    seed = await seed_set(w)
    sfp_value = {
        "component_code": "supplementary_feeding",
        "rule_key": "sfp.admission.muac_range_mm",
        "value_type": "range",
        "value": {"min": 115, "max": 125, "min_inclusive": True, "max_inclusive": False},
        "unit": "mm",
        "source_reference": "Placeholder until the TSFP protocol arrives",
        "notes": "SFP-scoped value stored without any schema change",
    }
    created = await call(
        w,
        "POST",
        RULES,
        201,
        json=draft_body(
            "ng_fmoh_cmam_2027_draft",
            clone_from_rule_set_id=seed["id"],
            values=[sfp_value],
        ),
    )
    assert created["status"] == "draft" and created["cloned_from_rule_set_id"] == seed["id"]
    assert len(created["values"]) == len(seed["values"]) + 1
    assert {v["status"] for v in created["values"]} == {"provisional"}
    sfp = next(v for v in created["values"] if v["component_code"] == "supplementary_feeding")
    assert sfp["value"] == sfp_value["value"]
    assert (await seed_set(w))["values"] == seed["values"]  # source set untouched

    duplicate_clone = await w.env.client.post(
        RULES,
        headers=w.headers,
        json=draft_body("another_draft", clone_from_rule_set_id=seed["id"]),
    )
    assert duplicate_clone.status_code == 409
    assert duplicate_clone.json()["error"]["code"] == "CLINICAL_RULE_VALUE_DUPLICATE"
    duplicate_code = await w.env.client.post(RULES, headers=w.headers, json=draft_body(SEED))
    assert duplicate_code.json()["error"]["code"] == "CLINICAL_RULE_SET_CODE_EXISTS"
    for invalid in [
        draft_body("bad_type", values=[{**sfp_value, "value": 115}]),
        draft_body(
            "bad_range", values=[{**sfp_value, "value": {**sfp_value["value"], "min": 130}}]
        ),
        draft_body("bad_key", values=[{**sfp_value, "rule_key": "Admission..muac"}]),
        draft_body("bad_component", values=[{**sfp_value, "component_code": "sfp"}]),
        draft_body(
            "no_source",
            values=[{k: v for k, v in sfp_value.items() if k != "source_reference"}],
        ),
        draft_body("twice", values=[sfp_value, sfp_value]),
        draft_body("bad_dates", effective_to="2026-01-01"),
        draft_body("Bad Code"),
        draft_body("bad_duration", values=[{**sfp_value, "value_type": "duration", "value": 2}]),
        draft_body(
            "bad_table",
            values=[
                {
                    **sfp_value,
                    "value_type": "table",
                    "value": {"columns": ["a", "b"], "rows": [["1"]]},
                    "unit": None,
                }
            ],
        ),
        {**draft_body("extra"), "status": "approved"},
    ]:
        response = await w.env.client.post(RULES, headers=w.headers, json=invalid)
        assert response.status_code == 422, invalid

    base = f"{RULES}/{created['id']}/values/{sfp['rule_key']}"
    wrong_shape = await w.env.client.patch(
        base,
        headers=w.headers,
        json={"expected_updated_at": sfp["updated_at"], "value_type": "integer"},
    )
    assert wrong_shape.status_code == 400
    assert wrong_shape.json()["error"]["code"] == "CLINICAL_RULE_VALUE_INVALID"
    edited = await call(
        w,
        "PATCH",
        base,
        json={
            "expected_updated_at": sfp["updated_at"],
            "value": {"min": 115, "max": 125, "min_inclusive": True, "max_inclusive": True},
            "notes": "Edited in draft",
        },
    )
    assert edited["value"]["max_inclusive"] is True and edited["status"] == "provisional"
    stale = await w.env.client.patch(
        base, headers=w.headers, json={"expected_updated_at": sfp["updated_at"], "notes": "x"}
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CLINICAL_RULE_VERSION_CONFLICT"

    unapproved = await w.env.client.post(
        f"{RULES}/{created['id']}/approve",
        headers=w.headers,
        json={"expected_updated_at": created["updated_at"]},
    )
    assert unapproved.json()["error"]["code"] == "CLINICAL_RULE_SET_VALUES_UNAPPROVED"
    ready = await approve_all(w, await call(w, "GET", f"{RULES}/{created['id']}"))
    assert {v["status"] for v in ready["values"]} == {"approved"}
    approved_value = next(v for v in ready["values"] if v["id"] == sfp["id"])
    assert approved_value["approved_at"] and approved_value["approved_by_user_id"] == str(
        w.admin.id
    )
    frozen = await w.env.client.patch(
        base,
        headers=w.headers,
        json={"expected_updated_at": approved_value["updated_at"], "notes": "x"},
    )
    assert frozen.json()["error"]["code"] == "CLINICAL_RULE_VALUE_IMMUTABLE"

    # The seeded provisional set is in force from 2010 with no end, so it overlaps.
    overlap = await w.env.client.post(
        f"{RULES}/{created['id']}/approve",
        headers=w.headers,
        json={"expected_updated_at": ready["updated_at"]},
    )
    assert overlap.status_code == 409
    assert overlap.json()["error"]["code"] == "CLINICAL_RULE_SET_OVERLAP"
    retired_seed = await call(
        w,
        "POST",
        f"{RULES}/{seed['id']}/retire",
        json={"expected_updated_at": seed["updated_at"]},
    )
    assert retired_seed["status"] == "retired" and retired_seed["retired_by_user_id"]
    approved = await call(
        w,
        "POST",
        f"{RULES}/{created['id']}/approve",
        json={"expected_updated_at": ready["updated_at"]},
    )
    assert approved["status"] == "approved" and approved["approved_at"]

    for path, body in [
        (base, {"expected_updated_at": approved_value["updated_at"], "notes": "x"}),
        (
            f"{RULES}/{seed['id']}/values/{seed['values'][0]['rule_key']}",
            {"expected_updated_at": seed["values"][0]["updated_at"], "notes": "x"},
        ),
    ]:
        response = await w.env.client.patch(path, headers=w.headers, json=body)
        assert response.json()["error"]["code"] == "CLINICAL_RULE_SET_IMMUTABLE"
    again = await w.env.client.post(
        f"{RULES}/{created['id']}/approve",
        headers=w.headers,
        json={"expected_updated_at": approved["updated_at"]},
    )
    assert again.json()["error"]["code"] == "CLINICAL_RULE_SET_IMMUTABLE"
    retired = await call(
        w,
        "POST",
        f"{RULES}/{created['id']}/retire",
        json={"expected_updated_at": approved["updated_at"]},
    )
    assert retired["status"] == "retired" and retired["approved_at"]
    twice = await w.env.client.post(
        f"{RULES}/{created['id']}/retire",
        headers=w.headers,
        json={"expected_updated_at": retired["updated_at"]},
    )
    assert twice.json()["error"]["code"] == "CLINICAL_RULE_SET_ALREADY_RETIRED"

    async with w.env.database.session_factory() as db, db.begin():
        # Nothing is ever deleted.
        assert await db.scalar(select(func.count()).select_from(ClinicalRuleSet)) == 2
        assert (
            await db.scalar(select(func.count()).select_from(ClinicalRuleValue))
            == 2 * len(seed["values"]) + 1
        )
        events = list(
            await db.scalars(
                select(AuditEvent).where(AuditEvent.event_code.like("CLINICAL_RULES.%"))
            )
        )
        codes = [e.event_code for e in events]
        assert codes.count(EventCode.CLINICAL_RULES_SET_CREATED.value) == 1
        assert codes.count(EventCode.CLINICAL_RULES_VALUE_UPDATED.value) == 1
        assert codes.count(EventCode.CLINICAL_RULES_VALUE_APPROVED.value) == len(created["values"])
        assert codes.count(EventCode.CLINICAL_RULES_SET_APPROVED.value) == 1
        assert codes.count(EventCode.CLINICAL_RULES_SET_RETIRED.value) == 2
        assert {e.category for e in events} == {"clinical_rules"}
        assert {e.location_id for e in events} == {None}
        serialized = json.dumps([e.details for e in events])
        for value in ("Edited in draft", "SFP-scoped value", "TSFP protocol", '"min"'):
            assert value not in serialized
        updated = next(
            e for e in events if e.event_code == EventCode.CLINICAL_RULES_VALUE_UPDATED.value
        )
        assert updated.details["changed_fields"] == ["notes", "value"]
        assert updated.details["rule_key"] == "sfp.admission.muac_range_mm"
        assert updated.details["component_code"] == "supplementary_feeding"


async def test_concurrent_approvals_keep_one_set_in_force(world):
    w = world
    seed = await seed_set(w)
    await call(
        w, "POST", f"{RULES}/{seed['id']}/retire", json={"expected_updated_at": seed["updated_at"]}
    )
    drafts = []
    for code, start in (("race_one", "2027-01-01"), ("race_two", "2027-06-01")):
        created = await call(w, "POST", RULES, 201, json=draft_body(code, effective_from=start))
        drafts.append(await approve_all(w, created))
    responses = await asyncio.gather(
        *(
            w.env.client.post(
                f"{RULES}/{draft['id']}/approve",
                headers=w.headers,
                json={"expected_updated_at": draft["updated_at"]},
            )
            for draft in drafts
        )
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    async with w.env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ClinicalRuleSet)
                .where(ClinicalRuleSet.status == "approved")
            )
            == 1
        )
    # A bounded set that ends before another starts does not overlap.
    bounded = await call(
        w,
        "POST",
        RULES,
        201,
        json=draft_body("bounded", effective_from="2011-01-01", effective_to="2011-12-31"),
    )
    bounded = await approve_all(w, bounded)
    await call(
        w,
        "POST",
        f"{RULES}/{bounded['id']}/approve",
        json={"expected_updated_at": bounded["updated_at"]},
    )


async def test_global_permissions_separate_manage_from_approve(world):
    w = world
    assert (await w.env.client.get(RULES)).status_code == 401
    assert (await w.env.client.post(RULES, json=draft_body("anon"))).status_code == 401
    assert (await w.env.client.get(RULES, headers=w.worker_headers)).status_code == 403
    # A location-scoped role never grants these global permissions.
    await role(w, "rules_at_site", ["clinical_rules.read", "clinical_rules.manage"])
    await grant(w, code="rules_at_site", node="af")
    assert (await w.env.client.get(RULES, headers=w.worker_headers)).status_code == 403

    await global_role(
        w, "rule_editor", ["clinical_rules.read", "clinical_rules.manage"], w.worker.id
    )
    editor = w.worker_headers
    seed = await seed_set(w)
    assert (await w.env.client.get(RULES, headers=editor)).json()["total"] == 1
    draft = await call(w, "POST", RULES, 201, headers=editor, json=draft_body("editor_draft"))
    value = draft["values"][0]
    await call(
        w,
        "PATCH",
        f"{RULES}/{draft['id']}/values/{value['rule_key']}",
        headers=editor,
        json={"expected_updated_at": value["updated_at"], "notes": "Editor note"},
    )
    for path, body in [
        (f"{RULES}/{draft['id']}/values/{value['rule_key']}/approve", {}),
        (f"{RULES}/{draft['id']}/approve", {}),
        (f"{RULES}/{seed['id']}/retire", {}),
    ]:
        response = await w.env.client.post(
            path, headers=editor, json={"expected_updated_at": draft["updated_at"], **body}
        )
        assert response.status_code == 403, path

    await global_role(w, "rule_reader", ["clinical_rules.read"], w.other.id)
    reader = await login(w.env, w.other.email)
    assert (await w.env.client.get(RULES, headers=reader)).status_code == 200
    assert (
        await w.env.client.post(RULES, headers=reader, json=draft_body("reader_draft"))
    ).status_code == 403
    for method in ("delete", "put"):
        response = await w.env.client.request(method, f"{RULES}/{seed['id']}", headers=w.headers)
        assert response.status_code == 405


async def test_rule_audit_failures_roll_back(world, monkeypatch):
    w = world
    seed = await seed_set(w)
    original = AuditService.record_event

    async def fail_event(self, code, **kwargs):
        if str(code).startswith("CLINICAL_RULES."):
            raise RuntimeError("synthetic clinical rule audit failure")
        return await original(self, code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_event)
    value = seed["values"][0]
    for method, path, body in [
        ("POST", RULES, draft_body("rolled_back", clone_from_rule_set_id=seed["id"], values=[])),
        (
            "PATCH",
            f"{RULES}/{seed['id']}/values/{value['rule_key']}",
            {"expected_updated_at": value["updated_at"], "notes": "Not kept"},
        ),
        (
            "POST",
            f"{RULES}/{seed['id']}/values/{value['rule_key']}/approve",
            {"expected_updated_at": value["updated_at"]},
        ),
        ("POST", f"{RULES}/{seed['id']}/retire", {"expected_updated_at": seed["updated_at"]}),
    ]:
        response = await w.env.client.request(method, path, headers=w.headers, json=body)
        assert response.status_code == 500, path
    monkeypatch.undo()
    assert await seed_set(w) == seed
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(ClinicalRuleSet)) == 1
        assert not await db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_code.like("CLINICAL_RULES.%"))
        )
        stored = await db.get(ClinicalRuleValue, UUID(value["id"]))
        assert stored.status == "provisional" and stored.notes == value["notes"]
