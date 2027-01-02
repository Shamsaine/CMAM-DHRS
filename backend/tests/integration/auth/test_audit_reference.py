import asyncio
import importlib.util
import json
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_locations import grant, role
from test_locations import world as world
from test_staff_access import administrator as administrator
from test_staff_access import login

from cmam_dhrs.modules.access.models import Permission, Role, RolePermission
from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.audit.events import EventCode, Source
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.sanitizer import UnsafeAuditDetails
from cmam_dhrs.modules.audit.service import AuditContext, AuditService
from cmam_dhrs.modules.auth.models import UserAccount
from cmam_dhrs.modules.auth.service import AuthService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.staff.models import StaffProfile

OTP_AND_SFP_SETS = [
    "ng_home_visit_reason",
    "ng_non_attendance_reason",
    "ng_otp_appetite",
    "ng_otp_conjunctivae_palmar_coloration",
    "ng_otp_consciousness",
    "ng_otp_dehydration",
    "ng_otp_ears",
    "ng_otp_entry_category",
    "ng_otp_entry_subtype",
    "ng_otp_exit_category",
    "ng_otp_extremities",
    "ng_otp_eyes",
    "ng_otp_hiv_test_result",
    "ng_otp_lymph_nodes",
    "ng_otp_mouth",
    "ng_otp_oedema_grade",
    "ng_otp_paracheck",
    "ng_otp_referral_source",
    "ng_otp_respiration_rate_band",
    "ng_otp_rutf_test",
    "ng_otp_skin_changes",
    "ng_otp_stools_per_day",
    "ng_otp_treatment_medication",
    "ng_otp_treatment_timing",
    "ng_otp_visit_outcome",
    "ng_transfer_reason_to_inpatient",
    "ng_transfer_reason_to_outpatient",
    "sex",
    "sfp_entry_category",
    "sfp_intervention_type",
    "sfp_exit_category",
]

pytestmark = pytest.mark.integration
REF = "/api/v1/reference-data"
AUDIT = "/api/v1/audit/events"


async def request(env, admin, method, path, expected=200, **kwargs):
    response = await env.client.request(
        method, path, headers=admin.headers if hasattr(admin, "headers") else admin, **kwargs
    )
    assert response.status_code == expected, response.text
    return response.json() if response.content else None


async def new_set(env, admin, code="example_list"):
    return await request(
        env,
        admin,
        "POST",
        REF + "/sets",
        201,
        json={"code": code, "name": "\u00c9ka O'Neil-\u014c\u1e63un"},
    )


async def new_value(env, admin, code="first", set_code="example_list", **extra):
    return await request(
        env,
        admin,
        "POST",
        REF + f"/sets/{set_code}/values",
        201,
        json={"code": code, "label": "\u00c9ka O'Neil-\u014c\u1e63un", **extra},
    )


async def events(env, **filters):
    async with env.database.session_factory() as db, db.begin():
        query = select(AuditEvent)
        for key, value in filters.items():
            query = query.where(getattr(AuditEvent, key) == value)
        return list(await db.scalars(query.order_by(AuditEvent.occurred_at, AuditEvent.id)))


@pytest.mark.parametrize(
    "operation", ["orm_update", "orm_delete", "sql_update", "sql_delete", "truncate"]
)
async def test_database_audit_immutability(auth_env, administrator, operation):
    event_id = (await events(auth_env))[0].id
    async with auth_env.database.session_factory() as db:
        with pytest.raises(DBAPIError, match="append-only"):
            async with db.begin():
                if operation == "orm_update":
                    item = await db.get(AuditEvent, event_id)
                    item.details = {"tampered": True}
                    await db.flush()
                elif operation == "orm_delete":
                    await db.delete(await db.get(AuditEvent, event_id))
                    await db.flush()
                else:
                    sql = {
                        "sql_update": "UPDATE audit_events SET details = '{}'::jsonb",
                        "sql_delete": "DELETE FROM audit_events",
                        "truncate": "TRUNCATE audit_events",
                    }[operation]
                    await db.execute(text(sql))
    assert (await events(auth_env, id=event_id))[0].details != {"tampered": True}


async def test_audit_request_actor_resource_context_and_filters(auth_env, administrator):
    request_id = str(uuid4())
    response = await auth_env.client.post(
        REF + "/sets",
        headers={**administrator.headers, "X-Request-ID": request_id},
        json={"code": "example", "name": "Display"},
    )
    assert response.status_code == 201
    item = (await events(auth_env, event_code=EventCode.SET_CREATED))[0]
    assert item.actor_user_id == administrator.user.id and str(item.request_id) == request_id
    assert item.source == "api" and item.resource_type == "reference_set"
    assert str(item.resource_id) == response.json()["id"] and item.location_id is None
    assert item.details == {"set_code": "example"}
    filters = {
        "event_code": item.event_code,
        "category": item.category,
        "actor_user_id": str(item.actor_user_id),
        "resource_type": item.resource_type,
        "resource_id": str(item.resource_id),
        "request_id": request_id,
        "source": "api",
        "outcome": "success",
        "occurred_from": "2000-01-01T00:00:00Z",
        "occurred_to": "2100-01-01T00:00:00Z",
        "page_size": 1,
    }
    result = await request(auth_env, administrator, "GET", AUDIT, params=filters)
    assert result["total"] == 1 and result["items"][0]["id"] == str(item.id)
    await request(
        auth_env,
        administrator,
        "GET",
        AUDIT,
        422,
        params={"occurred_from": "2026-10-20T00:00:00Z", "occurred_to": "2026-10-18T00:00:00Z"},
    )
    await request(
        auth_env, administrator, "GET", AUDIT, 422, params={"occurred_from": "2026-10-18T00:00:00"}
    )
    for params in [{"page_size": 101}, {"page": 0}]:
        await request(auth_env, administrator, "GET", AUDIT, 422, params=params)
    detail = await request(auth_env, administrator, "GET", AUDIT + "/" + str(item.id))
    assert detail["id"] == str(item.id)
    script_events = await events(auth_env, event_code=EventCode.SYSTEM_ADMIN_BOOTSTRAPPED)
    assert len(script_events) == 1 and script_events[0].source == "script"
    assert script_events[0].actor_user_id is None and script_events[0].request_id is None


async def test_audit_scope_global_override_hidden_counts_and_immediate_revoke(world):
    w = world
    await role(w, "auditor", ["audit.read"])
    assignment = await grant(w, code="auditor", node="a1")
    ids = {}
    async with w.env.database.session_factory() as db, db.begin():
        for key in ["a", "a1", "af", "a2", "bf", "global"]:
            event = await AuditService(db).record_event(
                EventCode.LOCATION_UPDATED,
                location_id=UUID(w.nodes[key]["id"]) if key != "global" else None,
                details={"marker": key},
                context=AuditContext(Source.WORKER),
            )
            ids[key] = str(event.id)
    result = await request(
        w.env, w.worker_headers, "GET", AUDIT, params={"source": "worker", "page_size": 1}
    )
    assert result["total"] == 2 and len(result["items"]) == 1
    for key in ["a1", "af"]:
        await request(w.env, w.worker_headers, "GET", AUDIT + "/" + ids[key])
    for key in ["a", "a2", "bf", "global"]:
        await request(w.env, w.worker_headers, "GET", AUDIT + "/" + ids[key], 404)
    for params in [
        {"location_id": w.nodes["b"]["id"]},
        {"resource_type": "reference_set"},
        {"event_code": "ACCESS.SYSTEM_ADMIN_BOOTSTRAPPED"},
    ]:
        hidden = await request(w.env, w.worker_headers, "GET", AUDIT, params=params)
        assert hidden["total"] == 0 and hidden["items"] == []
    all_events = await request(w.env, w.headers, "GET", AUDIT, params={"source": "worker"})
    assert all_events["total"] == 6
    assert [(row["occurred_at"], row["id"]) for row in all_events["items"]] == sorted(
        [(row["occurred_at"], row["id"]) for row in all_events["items"]], reverse=True
    )
    await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/access/location-assignments/" + assignment["id"] + "/revoke",
        json={"reason": "Ended"},
    )
    await request(w.env, w.worker_headers, "GET", AUDIT, 403)


async def test_reference_reads_lifecycle_sorting_unicode_and_audits(
    auth_env, administrator, account_factory
):
    user = await account_factory()
    headers = await login(auth_env, user.email)
    parent = await new_set(auth_env, administrator)
    assert parent["name"].startswith("\u00c9") and not parent["is_system"]
    first = await new_value(auth_env, administrator, "first", sort_order=3)
    second = await new_value(auth_env, administrator, "second", sort_order=1, valid_to="2000-01-01")
    await request(
        auth_env,
        administrator,
        "PATCH",
        REF + "/sets/example_list",
        json={"name": "Renamed", "description": "Display help"},
    )
    await request(
        auth_env,
        administrator,
        "PATCH",
        REF + "/values/" + first["id"],
        json={"label": "\u00c9dited", "description": "Display help", "sort_order": 2},
    )
    values = await request(auth_env, headers, "GET", REF + "/sets/example_list/values")
    assert [row["code"] for row in values["items"]] == [
        "second",
        "first",
    ]  # dates do not auto-hide values
    assert values["items"][1]["label"] == "\u00c9dited"
    await request(auth_env, headers, "GET", REF + "/sets")
    await request(auth_env, headers, "GET", REF + "/sets/example_list")
    await request(auth_env, headers, "GET", REF + "/sets", 403, params={"include_inactive": True})
    await request(
        auth_env,
        headers,
        "GET",
        REF + "/sets/example_list/values",
        403,
        params={"include_inactive": True},
    )
    await request(
        auth_env, headers, "POST", REF + "/sets", 403, json={"code": "denied", "name": "Denied"}
    )
    await request(auth_env, headers, "GET", AUDIT, 403)
    await request(auth_env, administrator, "POST", REF + "/values/" + first["id"] + "/deactivate")
    assert (await request(auth_env, headers, "GET", REF + "/sets/example_list/values"))[
        "total"
    ] == 1
    assert (
        await request(
            auth_env,
            administrator,
            "GET",
            REF + "/sets/example_list/values",
            params={"include_inactive": True},
        )
    )["total"] == 2
    await request(auth_env, administrator, "POST", REF + "/sets/example_list/deactivate")
    remaining_sets = await request(
        auth_env, headers, "GET", REF + "/sets", params={"page_size": 100}
    )
    assert [item["code"] for item in remaining_sets["items"]] == [
        "ng_home_visit_reason",
        "ng_non_attendance_reason",
        "ng_otp_appetite",
        "ng_otp_conjunctivae_palmar_coloration",
        "ng_otp_consciousness",
        "ng_otp_dehydration",
        "ng_otp_ears",
        "ng_otp_entry_category",
        "ng_otp_entry_subtype",
        "ng_otp_exit_category",
        "ng_otp_extremities",
        "ng_otp_eyes",
        "ng_otp_hiv_test_result",
        "ng_otp_lymph_nodes",
        "ng_otp_mouth",
        "ng_otp_oedema_grade",
        "ng_otp_paracheck",
        "ng_otp_referral_source",
        "ng_otp_respiration_rate_band",
        "ng_otp_rutf_test",
        "ng_otp_skin_changes",
        "ng_otp_stools_per_day",
        "ng_otp_treatment_medication",
        "ng_otp_treatment_timing",
        "ng_otp_visit_outcome",
        "ng_transfer_reason_to_inpatient",
        "ng_transfer_reason_to_outpatient",
        "sex",
        "sfp_entry_category",
        "sfp_exit_category",
        "sfp_intervention_type",
    ]
    await request(auth_env, headers, "GET", REF + "/sets/example_list", 404)
    await request(auth_env, headers, "GET", REF + "/sets/example_list/values", 404)
    assert not (await request(auth_env, administrator, "GET", REF + "/sets/example_list"))[
        "is_active"
    ]
    await request(
        auth_env,
        administrator,
        "POST",
        REF + "/sets/example_list/values",
        409,
        json={"code": "blocked", "label": "Blocked"},
    )
    await request(
        auth_env, administrator, "POST", REF + "/values/" + first["id"] + "/reactivate", 409
    )
    await request(auth_env, administrator, "POST", REF + "/sets/example_list/reactivate")
    assert (await request(auth_env, headers, "GET", REF + "/sets/example_list/values"))["items"][0][
        "id"
    ] == second["id"]
    await request(auth_env, administrator, "POST", REF + "/values/" + first["id"] + "/reactivate")
    assert (await request(auth_env, headers, "GET", REF + "/sets/example_list/values"))[
        "total"
    ] == 2
    codes = {event.event_code for event in await events(auth_env, category="reference_data")}
    assert codes == {code.value for code in EventCode if code.value.startswith("REFERENCE.")}
    updates = await events(auth_env, event_code=EventCode.VALUE_UPDATED)
    assert updates[0].details == {
        "set_code": "example_list",
        "value_code": "first",
        "changed_fields": ["description", "label", "sort_order"],
    }


async def test_reference_duplicates_identity_dates_and_system_protection(auth_env, administrator):
    parent = await new_set(auth_env, administrator)
    value = await new_value(auth_env, administrator, valid_from="2026-10-18")
    await request(
        auth_env,
        administrator,
        "POST",
        REF + "/sets",
        409,
        json={"code": parent["code"], "name": "Duplicate"},
    )
    await request(
        auth_env,
        administrator,
        "POST",
        REF + "/sets/example_list/values",
        409,
        json={"code": "first", "label": "Duplicate"},
    )
    await new_set(auth_env, administrator, "another_list")
    await new_value(auth_env, administrator, set_code="another_list")
    for changes in [{"code": "new"}, {"is_system": True}, {"is_active": False}]:
        await request(
            auth_env, administrator, "PATCH", REF + "/sets/example_list", 422, json=changes
        )
    for changes in [{"code": "new"}, {"reference_set_id": parent["id"]}, {"is_active": False}]:
        await request(
            auth_env, administrator, "PATCH", REF + "/values/" + value["id"], 422, json=changes
        )
    await request(
        auth_env,
        administrator,
        "PATCH",
        REF + "/values/" + value["id"],
        400,
        json={"valid_to": "2026-10-17"},
    )
    await request(
        auth_env,
        administrator,
        "PATCH",
        REF + "/values/" + value["id"],
        json={"valid_to": "2026-10-18"},
    )
    await request(
        auth_env,
        administrator,
        "POST",
        REF + "/sets",
        422,
        json={"code": "system", "name": "System", "is_system": True},
    )
    async with auth_env.database.session_factory() as db, db.begin():
        system = ReferenceSet(code="system_fixture", name="Synthetic system set", is_system=True)
        db.add(system)
        await db.flush()
        system_value = ReferenceValue(reference_set_id=system.id, code="one", label="One")
        db.add(system_value)
        await db.flush()
        system_id = str(system_value.id)
    for method, path, body in [
        ("PATCH", "/sets/system_fixture", {"name": "Edit"}),
        ("POST", "/sets/system_fixture/deactivate", None),
        ("POST", "/sets/system_fixture/reactivate", None),
        ("POST", "/sets/system_fixture/values", {"code": "two", "label": "Two"}),
        ("PATCH", "/values/" + system_id, {"label": "Edit"}),
        ("POST", "/values/" + system_id + "/deactivate", None),
        ("POST", "/values/" + system_id + "/reactivate", None),
    ]:
        await request(auth_env, administrator, method, REF + path, 409, json=body)
    for path in ["/sets/example_list", "/values/" + value["id"]]:
        await request(auth_env, administrator, "DELETE", REF + path, 405)


@pytest.mark.parametrize("target", ["staff", "set", "value", "role", "location"])
async def test_audit_insert_failure_rolls_back_business_mutation(
    auth_env, administrator, monkeypatch, target
):
    parent = await new_set(auth_env, administrator)
    value = await new_value(auth_env, administrator)
    staff = await request(
        auth_env,
        administrator,
        "POST",
        "/api/v1/staff",
        201,
        json={"email": "new@example.com", "first_name": "Original", "last_name": "Person"},
    )
    loc = await request(
        auth_env,
        administrator,
        "POST",
        "/api/v1/locations",
        201,
        json={"type": "state", "name": "Original"},
    )
    r = await request(
        auth_env,
        administrator,
        "POST",
        "/api/v1/access/roles",
        201,
        json={"code": "example_role", "name": "Original"},
    )
    before = len(await events(auth_env))
    original = AuditService.record_event

    async def fail(self, code, **kwargs):
        # An actual audit FK violation, after the business mutation is flushed.
        return await original(self, code, **{**kwargs, "actor_user_id": uuid4()})

    monkeypatch.setattr(AuditService, "record_event", fail)
    path, body, expected = {
        "staff": ("/api/v1/staff/" + staff["id"], {"first_name": "Changed"}, 409),
        "set": (REF + "/sets/example_list", {"name": "Changed"}, 500),
        "value": (REF + "/values/" + value["id"], {"label": "Changed"}, 500),
        "role": ("/api/v1/access/roles/" + r["id"], {"name": "Changed"}, 500),
        "location": ("/api/v1/locations/" + loc["id"], {"name": "Changed"}, 500),
    }[target]
    await request(auth_env, administrator, "PATCH", path, expected, json=body)
    assert len(await events(auth_env)) == before
    async with auth_env.database.session_factory() as db, db.begin():
        assert (await db.get(StaffProfile, UUID(staff["id"]))).first_name == "Original"
        assert (await db.get(ReferenceSet, UUID(parent["id"]))).name == parent["name"]
        assert (await db.get(ReferenceValue, UUID(value["id"]))).label == value["label"]
        assert (await db.get(Location, UUID(loc["id"]))).name == "Original"
        assert (await db.get(Role, UUID(r["id"]))).name == "Original"


async def test_explicit_rollback_removes_business_and_audit(auth_env):
    async with auth_env.database.session_factory() as db:
        with pytest.raises(RuntimeError, match="abort"):
            async with db.begin():
                parent = ReferenceSet(code="rollback", name="Rollback")
                db.add(parent)
                await db.flush()
                await AuditService(db).record_event(
                    EventCode.SET_CREATED, resource_type="reference_set", resource_id=parent.id
                )
                raise RuntimeError("abort")
    async with auth_env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceSet)
                .where(ReferenceSet.code.notin_(OTP_AND_SFP_SETS))
            )
            == 0
        )
        assert await db.scalar(select(func.count()).select_from(AuditEvent)) == 0


@pytest.mark.parametrize(
    "details",
    [
        {"password": "sensitive"},
        {"nested": [{"access_token": "sensitive"}]},
        {"safe": {"Cookie": "sensitive"}},
    ],
)
async def test_unsafe_metadata_never_persisted(auth_env, details):
    async with auth_env.database.session_factory() as db:
        with pytest.raises(UnsafeAuditDetails):
            async with db.begin():
                await AuditService(db).record_event(EventCode.STAFF_CREATED, details=details)
    assert await events(auth_env) == []


async def test_domain_events_and_auth_secrets_excluded(world):
    w = world
    staff = await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/staff",
        201,
        json={"email": "pending@example.com", "first_name": "Synthetic", "last_name": "Person"},
    )
    await request(
        w.env, w.headers, "PATCH", "/api/v1/staff/" + staff["id"], json={"job_title": "Coordinator"}
    )
    await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/staff/" + staff["id"] + "/disable",
        json={"reason": "Admin change"},
    )
    await request(w.env, w.headers, "POST", "/api/v1/staff/" + staff["id"] + "/reactivate")
    await role(w, "global_test", ["staff.read"], scope="global")
    assignment = await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/access/global-assignments",
        201,
        json={"user_id": str(w.worker.id), "role_code": "global_test"},
    )
    await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/access/global-assignments/" + assignment["id"] + "/revoke",
        json={"reason": "Ended"},
    )
    local_role = await role(w, "local_test", ["locations.read"])
    assigned = await grant(w, code="local_test")
    await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/access/location-assignments/" + assigned["id"] + "/revoke",
        json={"reason": "Ended"},
    )
    for active in [False, True]:
        await request(
            w.env,
            w.headers,
            "PATCH",
            "/api/v1/access/roles/" + local_role["id"],
            json={"is_active": active},
        )
    loc = await request(
        w.env,
        w.headers,
        "POST",
        "/api/v1/locations",
        201,
        json={"type": "state", "name": "\u00c9ka O'Neil"},
    )
    assert loc["name"] == "\u00c9ka O'Neil"
    await request(
        w.env, w.headers, "PATCH", "/api/v1/locations/" + loc["id"], json={"name": "Updated"}
    )
    for action in ["deactivate", "reactivate"]:
        await request(w.env, w.headers, "POST", "/api/v1/locations/" + loc["id"] + "/" + action)
    async with w.env.database.session_factory() as db:
        activation = await AuthService(db, w.env.settings).issue_activation(
            UUID(staff["user_account_id"])
        )
    old_password = "A completely synthetic password for audit tests"
    new_password = "A different synthetic password for audit tests"
    await request(
        w.env,
        {},
        "POST",
        "/api/v1/auth/activate",
        204,
        json={"token": activation.get_secret_value(), "password": old_password},
    )
    response = await request(
        w.env,
        {},
        "POST",
        "/api/v1/auth/login",
        json={"email": "pending@example.com", "password": old_password},
    )
    headers = {"Authorization": "Bearer " + response["access_token"]}
    await request(
        w.env,
        headers,
        "POST",
        "/api/v1/auth/change-password",
        204,
        json={"current_password": old_password, "new_password": new_password},
    )
    rows = await events(w.env)
    required = {
        code.value
        for code in EventCode
        if code.value.startswith(("STAFF.", "ACCESS.", "LOCATION.", "AUTH."))
    }
    assert required <= {row.event_code for row in rows}
    local_events = [
        row
        for row in rows
        if row.event_code in [EventCode.LOCATION_ROLE_ASSIGNED, EventCode.LOCATION_ROLE_REVOKED]
    ]
    assert all(str(row.location_id) == w.nodes["a"]["id"] for row in local_events)
    auth_events = [row for row in rows if row.category == "authentication"]
    assert all(str(row.actor_user_id) == staff["user_account_id"] for row in auth_events)
    encoded = json.dumps([row.details for row in rows])
    for secret in [
        old_password,
        new_password,
        activation.get_secret_value(),
        response["access_token"],
    ]:
        assert secret not in encoded


@pytest.mark.parametrize(
    "violation",
    [
        "set_duplicate",
        "set_blank",
        "value_duplicate",
        "value_blank",
        "value_fk",
        "dates",
        "set_delete",
        "actor_fk",
        "audit_category",
        "audit_outcome",
        "audit_source",
    ],
)
async def test_new_database_constraints(auth_env, violation):
    async with auth_env.database.session_factory() as db, db.begin():
        parent = ReferenceSet(code="example", name="Example")
        db.add(parent)
        await db.flush()
        db.add(ReferenceValue(reference_set_id=parent.id, code="one", label="One"))
        await db.flush()
        parent_id = parent.id
    async with auth_env.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            async with db.begin():
                if violation == "set_delete":
                    await db.execute(text("DELETE FROM reference_sets"))
                elif violation.startswith("set"):
                    db.add(
                        ReferenceSet(
                            code="example" if violation == "set_duplicate" else "", name="Example"
                        )
                    )
                elif violation.startswith("audit") or violation == "actor_fk":
                    fields = {
                        "event_code": "STAFF.CREATED",
                        "category": "staff",
                        "source": "system",
                    }
                    if violation == "actor_fk":
                        fields["actor_user_id"] = uuid4()
                    else:
                        fields[violation.removeprefix("audit_")] = "invalid"
                    db.add(AuditEvent(**fields))
                else:
                    fields = {"reference_set_id": parent_id, "code": "two", "label": "Two"}
                    if violation == "value_duplicate":
                        fields["code"] = "one"
                    if violation == "value_blank":
                        fields["label"] = " "
                    if violation == "value_fk":
                        fields["reference_set_id"] = uuid4()
                    if violation == "dates":
                        fields.update(valid_from=date(2026, 10, 18), valid_to=date(2026, 10, 17))
                    db.add(ReferenceValue(**fields))
                await db.flush()


async def test_stage5_roundtrip_seed_metadata_and_preserved_prior_data(auth_env, administrator):
    await new_set(auth_env, administrator)
    spec = importlib.util.spec_from_file_location(
        "stage5_migration", Path("alembic/versions/5e93b02f8d17_immutable_audit_reference_data.py")
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "4d82a91e7c06"
    async with auth_env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_required_data)
        await connection.run_sync(migration.seed_required_data)
    await auth_env.migrate("4d82a91e7c06", downgrade=True)
    async with auth_env.database.session_factory() as db, db.begin():
        assert await db.get(UserAccount, administrator.user.id)
        assert await db.scalar(select(func.count()).select_from(Permission)) == 13
        assert not await db.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_proc "
                "WHERE proname='reject_audit_mutation' "
                "AND pronamespace=current_schema()::regnamespace)"
            )
        )
    await auth_env.migrate()
    async with auth_env.database.session_factory() as db, db.begin():
        assert (
            await db.scalar(select(func.count()).select_from(Permission)) == len(PERMISSIONS) == 62
        )
        assert await db.scalar(select(func.count()).select_from(RolePermission)) == len(PERMISSIONS)
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ReferenceSet)
                .where(ReferenceSet.code.notin_(OTP_AND_SFP_SETS))
            )
            == 0
        )
        assert await db.scalar(select(func.count()).select_from(AuditEvent)) == 0
        assert await db.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_trigger "
                "WHERE tgname='audit_events_immutable' "
                "AND tgrelid='audit_events'::regclass)"
            )
        )
    async with auth_env.database.engine.begin() as connection:

        def check(sync):
            from alembic.config import Config

            from alembic import command

            config = Config("alembic.ini")
            config.attributes["connection"] = sync
            command.check(config)
            assert len(inspect(sync).get_indexes("audit_events")) == 7

        await connection.run_sync(check)


async def test_concurrent_reference_duplicate_and_parent_deactivation(auth_env, administrator):
    body = {"code": "example_list", "name": "Example"}
    results = await asyncio.gather(
        *[
            auth_env.client.post(REF + "/sets", headers=administrator.headers, json=body)
            for _ in range(2)
        ]
    )
    assert sorted(response.status_code for response in results) == [201, 409]
    created, deactivated = await asyncio.gather(
        auth_env.client.post(
            REF + "/sets/example_list/values",
            headers=administrator.headers,
            json={"code": "one", "label": "One"},
        ),
        auth_env.client.post(REF + "/sets/example_list/deactivate", headers=administrator.headers),
    )
    assert created.status_code in (201, 409) and deactivated.status_code == 200
    assert len(await events(auth_env, event_code=EventCode.VALUE_CREATED)) == (
        1 if created.status_code == 201 else 0
    )


async def test_location_manager_cannot_manage_global_reference_data(world):
    w = world
    await role(w, "scoped_reference", ["reference_data.manage"])
    await grant(w, "scoped_reference", "a")
    await new_set(w.env, w.headers)
    headers = await login(w.env, w.worker.email)
    await request(w.env, headers, "GET", REF + "/sets")
    await request(w.env, headers, "GET", REF + "/sets", 403, params={"include_inactive": True})
    await request(
        w.env,
        headers,
        "POST",
        REF + "/sets",
        403,
        json={"code": "denied", "name": "Denied"},
    )
