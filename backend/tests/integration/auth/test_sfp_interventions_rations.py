import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from test_locations import grant, login, role
from test_sfp import CREATE_READ, SFP, admission_body, allow_sfp, patient

from cmam_dhrs.modules.access.models import (
    LocationRoleAssignment,
    Permission,
    Role,
    RolePermission,
)
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import ComponentEnrollment
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.models import (
    SfpAdmission,
    SfpFollowUpVisit,
    SfpInterventionRecord,
    SfpRationIssue,
)

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
INTERVENTIONS = "/api/v1/sfp/interventions"
RATION_ISSUES = "/api/v1/sfp/ration-issues"
STAGE10_PERMISSIONS = [
    "sfp.interventions.read",
    "sfp.interventions.create",
    "sfp.interventions.correct",
    "sfp.rations.read",
    "sfp.rations.create",
    "sfp.rations.correct",
    "sfp.visits.create",
]
EVENTS = {
    EventCode.SFP_INTERVENTION_RECORDED,
    EventCode.SFP_INTERVENTION_CORRECTED,
    EventCode.SFP_RATION_ISSUE_RECORDED,
    EventCode.SFP_RATION_ISSUE_CORRECTED,
}


async def create_admission(world):
    await allow_sfp(world, permissions=CREATE_READ + STAGE10_PERMISSIONS)
    person = await patient(world, name="Stage Ten Child")
    response = await world.env.client.post(
        SFP,
        headers=world.worker_headers,
        json=admission_body(world, person["id"]),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def create_intervention(world, admission, *, expected=201, **body):
    response = await world.env.client.post(
        f"{SFP}/{admission['id']}/interventions",
        headers=world.worker_headers,
        json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-04", **body},
    )
    assert response.status_code == expected, response.text
    return response


async def create_ration(world, admission, *, expected=201, **body):
    response = await world.env.client.post(
        f"{SFP}/{admission['id']}/ration-issues",
        headers=world.worker_headers,
        json={
            "distribution_date": "2025-02-04",
            "ration_type": "Fortified blended food",
            "quantity": "12.375",
            "quantity_unit": "kg",
            **body,
        },
    )
    assert response.status_code == expected, response.text
    return response


async def test_intervention_categories_validation_history_detail_and_audit_minimisation(world):
    w = world
    admission = await create_admission(w)
    category_values = [
        ("vitamin_a", {}),
        ("mebendazole", {}),
        ("measles_vaccination", {}),
        ("epi_update", {}),
        ("other", {"other_description": "Source form other intervention marker"}),
    ]
    created = []
    for code, extra in category_values:
        response = await w.env.client.post(
            f"{SFP}/{admission['id']}/interventions",
            headers=w.worker_headers,
            json={"intervention_type_code": code, "occurred_on": "2025-02-04", **extra},
        )
        assert response.status_code == 201, response.text
        created.append(response.json())
    assert [item["intervention_type_code"] for item in created] == [
        "vitamin_a",
        "mebendazole",
        "measles_vaccination",
        "epi_update",
        "other",
    ]
    assert created[-1]["other_description"] == "Source form other intervention marker"
    for payload in [
        {"intervention_type_code": "other", "occurred_on": "2025-02-04"},
        {
            "intervention_type_code": "vitamin_a",
            "occurred_on": "2025-02-04",
            "other_description": "Not allowed on category",
        },
        {"intervention_type_code": "invented", "occurred_on": "2025-02-04"},
        {"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-02"},
        {"intervention_type_code": "vitamin_a", "occurred_on": "2999-01-01"},
    ]:
        response = await w.env.client.post(
            f"{SFP}/{admission['id']}/interventions",
            headers=w.worker_headers,
            json=payload,
        )
        assert response.status_code in {400, 422}, response.text
    history = await w.env.client.get(
        f"{SFP}/{admission['id']}/interventions?occurred_on_from=2025-02-04"
        "&occurred_on_to=2025-02-04&page_size=20",
        headers=w.worker_headers,
    )
    assert history.status_code == 200 and history.json()["total"] == 5
    detail = await w.env.client.get(
        INTERVENTIONS + "/" + created[0]["id"], headers=w.worker_headers
    )
    assert detail.status_code == 200 and detail.json()["admission"]["id"] == admission["id"]
    async with w.env.database.session_factory() as db, db.begin():
        reference = await db.scalar(
            select(ReferenceSet).where(ReferenceSet.code == "sfp_intervention_type")
        )
        values = list(
            await db.scalars(
                select(ReferenceValue)
                .where(ReferenceValue.reference_set_id == reference.id)
                .order_by(ReferenceValue.sort_order)
            )
        )
        assert reference.is_system and reference.is_active
        assert [value.code for value in values] == [item[0] for item in category_values]
        assert all(
            value.is_active and "not a treatment recommendation" in value.description
            for value in values
        )
        audits = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_INTERVENTION_RECORDED.value
                )
            )
        )
        assert len(audits) == 5
        serialized = json.dumps([event.details for event in audits], sort_keys=True)
        assert "Source form other intervention marker" not in serialized
        for event in audits:
            assert event.actor_user_id == w.worker.id
            assert event.details["sfp_admission_id"] == admission["id"]
            assert event.details["patient_id"] == admission["patient"]["id"]
            assert event.details["occurred_on"] == "2025-02-04"


async def test_intervention_correction_is_optimistic_and_never_audits_values(world):
    w = world
    admission = await create_admission(w)
    record = (
        await create_intervention(
            w,
            admission,
            intervention_type_code="other",
            other_description="Original private intervention description",
        )
    ).json()
    corrected = await w.env.client.patch(
        INTERVENTIONS + "/" + record["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": record["updated_at"],
            "intervention_type_code": "mebendazole",
            "occurred_on": "2025-02-05",
        },
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["other_description"] is None
    stale = await w.env.client.patch(
        INTERVENTIONS + "/" + record["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": record["updated_at"], "occurred_on": "2025-02-06"},
    )
    assert stale.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        event = await db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_code == EventCode.SFP_INTERVENTION_CORRECTED.value,
                AuditEvent.resource_id == UUID(record["id"]),
            )
        )
        serialized = json.dumps(event.details, sort_keys=True)
        assert event.actor_user_id == w.worker.id
        assert event.details["occurred_on"] == "2025-02-05"
        assert event.details["changed_fields"] == [
            "intervention_type_code",
            "occurred_on",
            "other_description",
        ]
        assert "Original private intervention description" not in serialized
        assert "mebendazole" not in serialized


async def test_ration_issues_allow_many_same_day_items_decimal_values_and_safe_audit(world):
    w = world
    admission = await create_admission(w)
    issued = []
    for number in range(15):
        created = await create_ration(
            w,
            admission,
            ration_type=f"Ration item private marker {number}",
            quantity=f"{number + 1}.125",
            quantity_unit="sachets unit marker",
        )
        assert created.json()["quantity"] == f"{number + 1}.125"
        issued.append(created.json())
    history = await w.env.client.get(
        f"{SFP}/{admission['id']}/ration-issues?distribution_date_from=2025-02-04"
        "&distribution_date_to=2025-02-04&page_size=20",
        headers=w.worker_headers,
    )
    assert history.status_code == 200
    assert history.json()["total"] == 15 and len(history.json()["items"]) == 15
    assert [item["id"] for item in history.json()["items"]] == [item["id"] for item in issued]
    detail = await w.env.client.get(RATION_ISSUES + "/" + issued[0]["id"], headers=w.worker_headers)
    assert detail.status_code == 200 and detail.json()["admission"]["id"] == admission["id"]
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpRationIssue)) == 15
        events = list(
            await db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_code == EventCode.SFP_RATION_ISSUE_RECORDED.value
                )
            )
        )
        serialized = json.dumps([event.details for event in events], sort_keys=True)
        assert len(events) == 15
        assert "Ration item private marker" not in serialized
        assert "sachets unit marker" not in serialized
        assert "1.125" not in serialized
        for event in events:
            assert event.actor_user_id == w.worker.id
            assert event.details["distribution_date"] == "2025-02-04"
            assert event.details["sfp_admission_id"] == admission["id"]


async def test_ration_validation_correction_and_audit_minimisation(world):
    w = world
    admission = await create_admission(w)
    w.worker_headers = await login(w.env, w.worker.email)
    invalid = [
        {"ration_type": "   "},
        {"ration_type": "Valid", "quantity": None},
        {"ration_type": "Valid", "quantity": "0"},
        {"ration_type": "Valid", "quantity": "-0.1"},
        {"ration_type": "Valid", "quantity": "NaN"},
        {"ration_type": "Valid", "quantity": "Infinity"},
        {"ration_type": "Valid", "quantity": "1.0001"},
        {"ration_type": "Valid", "quantity": "1", "quantity_unit": " "},
        {"ration_type": "X" * 201},
        {"ration_type": "Valid", "quantity": "1", "quantity_unit": "U" * 51},
        {"distribution_date": "2025-02-02"},
        {"distribution_date": "2999-01-01"},
    ]
    for change in invalid:
        expected = 400 if "distribution_date" in change else 422
        response = await create_ration(w, admission, expected=expected, **change)
        assert response.status_code == expected
    created = await create_ration(
        w,
        admission,
        ration_type="Private ration type before",
        quantity="2.375",
        quantity_unit="private unit before",
    )
    record = created.json()
    corrected = await w.env.client.patch(
        RATION_ISSUES + "/" + record["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": record["updated_at"],
            "ration_type": "Private ration type after",
            "quantity": "3.625",
            "quantity_unit": "private unit after",
            "distribution_date": "2025-02-05",
        },
    )
    assert corrected.status_code == 200 and corrected.json()["quantity"] == "3.625"
    stale = await w.env.client.patch(
        RATION_ISSUES + "/" + record["id"],
        headers=w.worker_headers,
        json={"expected_updated_at": record["updated_at"], "quantity": "5.000"},
    )
    assert stale.status_code == 409
    async with w.env.database.session_factory() as db, db.begin():
        event = await db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_code == EventCode.SFP_RATION_ISSUE_CORRECTED.value,
                AuditEvent.resource_id == UUID(record["id"]),
            )
        )
        serialized = json.dumps(event.details, sort_keys=True)
        assert event.details["changed_fields"] == [
            "distribution_date",
            "quantity",
            "quantity_unit",
            "ration_type",
        ]
        for value in [
            "Private ration type before",
            "Private ration type after",
            "2.375",
            "3.625",
            "private unit before",
            "private unit after",
        ]:
            assert value not in serialized


async def test_stage10_audit_failures_roll_back_create_and_correction(world, monkeypatch):
    w = world
    admission = await create_admission(w)
    original = AuditService.record_event

    async def fail_stage10(self, event_code, **kwargs):
        if event_code in EVENTS:
            raise RuntimeError("synthetic Stage 10 audit failure")
        return await original(self, event_code, **kwargs)

    monkeypatch.setattr(AuditService, "record_event", fail_stage10)
    assert (await create_intervention(w, admission, expected=500)).status_code == 500
    assert (await create_ration(w, admission, expected=500)).status_code == 500
    monkeypatch.setattr(AuditService, "record_event", original)
    intervention = await create_intervention(w, admission)
    ration = await create_ration(w, admission)
    monkeypatch.setattr(AuditService, "record_event", fail_stage10)
    failed_intervention = await w.env.client.patch(
        INTERVENTIONS + "/" + intervention.json()["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": intervention.json()["updated_at"],
            "occurred_on": "2025-02-05",
        },
    )
    failed_ration = await w.env.client.patch(
        RATION_ISSUES + "/" + ration.json()["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": ration.json()["updated_at"],
            "quantity": "25.000",
        },
    )
    assert failed_intervention.status_code == failed_ration.status_code == 500
    monkeypatch.setattr(AuditService, "record_event", original)
    async with w.env.database.session_factory() as db, db.begin():
        intervention_row = await db.get(SfpInterventionRecord, UUID(intervention.json()["id"]))
        ration_row = await db.get(SfpRationIssue, UUID(ration.json()["id"]))
        assert intervention_row.occurred_on == date(2025, 2, 4)
        assert ration_row.quantity == Decimal("12.375")
        assert await db.scalar(select(func.count()).select_from(SfpInterventionRecord)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpRationIssue)) == 1
        for event in EVENTS:
            assert await db.scalar(
                select(func.count()).where(AuditEvent.event_code == event.value)
            ) == (
                1
                if event
                in {EventCode.SFP_INTERVENTION_RECORDED, EventCode.SFP_RATION_ISSUE_RECORDED}
                else 0
            )


async def test_records_require_active_enrollment_but_history_remains_readable_and_correctable(
    world,
):
    w = world
    admission = await create_admission(w)
    intervention = await create_intervention(w, admission)
    ration = await create_ration(w, admission)
    async with w.env.database.session_factory() as db, db.begin():
        enrollment = await db.get(
            ComponentEnrollment, UUID(admission["component_enrollment"]["id"])
        )
        enrollment.ended_on = date(2025, 2, 10)
        enrollment.ended_by_user_id = w.worker.id
    assert (await create_intervention(w, admission, expected=409)).status_code == 409
    assert (await create_ration(w, admission, expected=409)).status_code == 409
    intervention_history = await w.env.client.get(
        f"{SFP}/{admission['id']}/interventions", headers=w.worker_headers
    )
    ration_history = await w.env.client.get(
        f"{SFP}/{admission['id']}/ration-issues", headers=w.worker_headers
    )
    assert intervention_history.status_code == ration_history.status_code == 200
    corrected_intervention = await w.env.client.patch(
        INTERVENTIONS + "/" + intervention.json()["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": intervention.json()["updated_at"],
            "occurred_on": "2025-02-05",
        },
    )
    corrected_ration = await w.env.client.patch(
        RATION_ISSUES + "/" + ration.json()["id"],
        headers=w.worker_headers,
        json={
            "expected_updated_at": ration.json()["updated_at"],
            "distribution_date": "2025-02-05",
        },
    )
    assert corrected_intervention.status_code == corrected_ration.status_code == 200


async def test_separate_permissions_and_location_scope_protect_stage10_records(world):
    w = world
    admission = await create_admission(w)
    intervention = await create_intervention(w, admission)
    ration = await create_ration(w, admission)
    read_permissions = [
        "patients.read",
        "sfp.admissions.read",
        "sfp.interventions.read",
        "sfp.rations.read",
    ]
    await role(w, code="stage10_reader", permissions=read_permissions)
    await grant(w, code="stage10_reader", node="af", user=w.other.id)
    reader_headers = await login(w.env, w.other.email)
    assert (
        await w.env.client.get(
            INTERVENTIONS + "/" + intervention.json()["id"], headers=reader_headers
        )
    ).status_code == 200
    assert (
        await w.env.client.post(
            f"{SFP}/{admission['id']}/interventions",
            headers=reader_headers,
            json={"intervention_type_code": "vitamin_a", "occurred_on": "2025-02-04"},
        )
    ).status_code == 403
    assert (
        await w.env.client.patch(
            RATION_ISSUES + "/" + ration.json()["id"],
            headers=reader_headers,
            json={"expected_updated_at": ration.json()["updated_at"], "quantity": "15.000"},
        )
    ).status_code == 403

    async with w.env.database.session_factory() as db, db.begin():
        assignment = await db.scalar(
            select(LocationRoleAssignment).where(
                LocationRoleAssignment.user_account_id == w.other.id,
                LocationRoleAssignment.location_id == UUID(w.nodes["af"]["id"]),
            )
        )
        assignment.location_id = UUID(w.nodes["bf"]["id"])
    remote = await login(w.env, w.other.email)
    for path in [
        INTERVENTIONS + "/" + intervention.json()["id"],
        RATION_ISSUES + "/" + ration.json()["id"],
        f"{SFP}/{admission['id']}/interventions",
        f"{SFP}/{admission['id']}/ration-issues",
    ]:
        response = await w.env.client.get(path, headers=remote)
        assert response.status_code == 404, response.text


def stage10_migration():
    path = Path("alembic/versions/4a9e6d1c7b32_sfp_interventions_and_ration_issues.py")
    spec = importlib.util.spec_from_file_location("stage10_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def test_stage10_migration_roundtrip_seeds_only_system_admin_and_preserves_prior_records(
    world,
):
    w = world
    admission = await create_admission(w)
    visit = await w.env.client.post(
        f"{SFP}/{admission['id']}/visits",
        headers=w.worker_headers,
        json={"visit_date": "2025-02-04", "weight_kg": "12.500"},
    )
    assert visit.status_code == 201, visit.text
    migration = stage10_migration()
    assert migration.revision == "4a9e6d1c7b32"
    assert migration.down_revision == "2c9f7e4b6a10"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(migration._seed_permissions)
        await connection.run_sync(migration._seed_permissions)
        await connection.run_sync(migration._seed_intervention_reference)
        await connection.run_sync(migration._seed_intervention_reference)
    await w.env.migrate("2c9f7e4b6a10", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert not await db.scalar(text("SELECT to_regclass('sfp_intervention_records')"))
        assert not await db.scalar(text("SELECT to_regclass('sfp_ration_issues')"))
        assert await db.scalar(select(func.count()).select_from(Permission)) == 24
        assert await db.get(SfpAdmission, UUID(admission["id"])) is not None
        assert await db.get(SfpFollowUpVisit, UUID(visit.json()["id"])) is not None
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "5e7c2a91d4f3"
        assert await db.scalar(select(func.count()).select_from(Permission)) == 49
        assert await db.get(SfpAdmission, UUID(admission["id"])) is not None
        assert await db.get(SfpFollowUpVisit, UUID(visit.json()["id"])) is not None
        grants = set(
            await db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .join(Role, Role.id == RolePermission.role_id)
                .where(Permission.code.like("sfp.%"), Role.code == "system_administrator")
            )
        )
        assert set(migration.PERMISSIONS) <= grants
        assert (
            await db.scalar(
                select(func.count())
                .select_from(RolePermission)
                .join(Permission)
                .where(Permission.code.in_(migration.PERMISSIONS))
            )
            == 6
        )


async def test_stage10_downgrade_refuses_existing_history(world):
    w = world
    admission = await create_admission(w)
    await create_intervention(w, admission)
    await create_ration(w, admission)
    with pytest.raises(RuntimeError, match="history exists"):
        await w.env.migrate("2c9f7e4b6a10", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(SfpInterventionRecord)) == 1
        assert await db.scalar(select(func.count()).select_from(SfpRationIssue)) == 1
        assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "5e7c2a91d4f3"
