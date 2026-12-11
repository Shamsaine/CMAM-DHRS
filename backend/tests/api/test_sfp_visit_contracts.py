from uuid import uuid4

import pytest
from sqlalchemy import UniqueConstraint

from cmam_dhrs.modules.sfp.exit_schemas import SfpExitCorrection, SfpExitCreate
from cmam_dhrs.modules.sfp.models import (
    SfpAdmission,
    SfpExitRecord,
    SfpFollowUpVisit,
    SfpInterventionRecord,
    SfpRationIssue,
)
from cmam_dhrs.modules.sfp.visit_schemas import (
    SfpFollowUpVisitCorrection,
    SfpFollowUpVisitCreate,
)


@pytest.mark.asyncio
async def test_sfp_visit_routes_are_authenticated_and_have_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    routes = {
        "/api/v1/sfp/admissions/{admission_id}/visits": {"get", "post"},
        "/api/v1/sfp/visits/{visit_id}": {"get", "patch"},
    }
    for path, methods in routes.items():
        assert set(schema["paths"][path]) == methods
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4())).replace("{visit_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_sfp_follow_up_visit_is_admission_scoped_and_has_no_identity_columns():
    columns = set(SfpFollowUpVisit.__table__.columns.keys())
    assert columns == {
        "id",
        "sfp_admission_id",
        "visit_date",
        "weight_kg",
        "height_cm",
        "muac_mm",
        "wfh_value",
        "wfh_reference_standard",
        "remarks",
        "created_at",
        "updated_at",
    }
    assert not {"patient_id", "episode_id", "service_location_id"} & columns
    assert "follow_up_visits" in SfpAdmission.__mapper__.relationships
    foreign_key = next(iter(SfpFollowUpVisit.__table__.foreign_keys))
    assert foreign_key.target_fullname == "sfp_admissions.id"
    assert foreign_key.ondelete == "RESTRICT"
    assert not any(
        isinstance(constraint, UniqueConstraint)
        for constraint in SfpFollowUpVisit.__table__.constraints
    )


def test_follow_up_requests_reject_identity_lifecycle_fields():
    forbidden = {
        "patient_id",
        "episode_id",
        "component_enrollment_id",
        "service_location_id",
        "sfp_admission_id",
        "actor_user_id",
        "admission_date",
    }
    assert not forbidden & set(SfpFollowUpVisitCreate.model_fields)
    assert not forbidden & set(SfpFollowUpVisitCorrection.model_fields)


@pytest.mark.asyncio
async def test_stage10_routes_are_authenticated_and_have_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    routes = {
        "/api/v1/sfp/admissions/{admission_id}/interventions": {"get", "post"},
        "/api/v1/sfp/interventions/{record_id}": {"get", "patch"},
        "/api/v1/sfp/admissions/{admission_id}/ration-issues": {"get", "post"},
        "/api/v1/sfp/ration-issues/{record_id}": {"get", "patch"},
    }
    for path, methods in routes.items():
        assert set(schema["paths"][path]) == methods
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4())).replace("{record_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_stage10_record_models_are_admission_scoped_without_inventory_or_patient_fields():
    for model, expected in [
        (
            SfpInterventionRecord,
            {
                "id",
                "sfp_admission_id",
                "intervention_type_id",
                "occurred_on",
                "other_description",
                "created_at",
                "updated_at",
            },
        ),
        (
            SfpRationIssue,
            {
                "id",
                "sfp_admission_id",
                "distribution_date",
                "ration_type",
                "quantity",
                "quantity_unit",
                "created_at",
                "updated_at",
            },
        ),
    ]:
        columns = set(model.__table__.columns.keys())
        assert columns == expected
        assert (
            not {
                "patient_id",
                "episode_id",
                "component_enrollment_id",
                "service_location_id",
                "actor_user_id",
                "weight_kg",
                "height_cm",
                "muac_mm",
                "wfh_value",
                "stock_id",
                "batch_id",
            }
            & columns
        )
        admission_fk = next(
            fk for fk in model.__table__.foreign_keys if fk.parent.name == "sfp_admission_id"
        )
        assert admission_fk.target_fullname == "sfp_admissions.id"
        assert admission_fk.ondelete == "RESTRICT"
        assert not any(isinstance(c, UniqueConstraint) for c in model.__table__.constraints)


@pytest.mark.asyncio
async def test_stage11_exit_routes_are_authenticated_and_have_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    routes = {
        "/api/v1/sfp/admissions/{admission_id}/exit": {"get", "post"},
        "/api/v1/sfp/exits/{exit_id}": {"get", "patch"},
    }
    for path, methods in routes.items():
        assert set(schema["paths"][path]) == methods
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403", "409"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4())).replace("{exit_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
    assert not any(
        "exit" in path and {"delete", "put"} & set(operations)
        for path, operations in schema["paths"].items()
    )


def test_stage11_exit_record_is_one_per_admission_without_identity_columns():
    columns = set(SfpExitRecord.__table__.columns.keys())
    assert columns == {
        "id",
        "sfp_admission_id",
        "exit_category_reference_id",
        "exit_date",
        "discharge_weight_kg",
        "discharge_height_cm",
        "discharge_muac_mm",
        "discharge_wfh_value",
        "discharge_wfh_reference_standard",
        "length_of_stay_days",
        "created_at",
        "updated_at",
    }
    unique_columns = [
        {column.name for column in constraint.columns}
        for constraint in SfpExitRecord.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    assert unique_columns == [{"sfp_admission_id"}]
    for fk in SfpExitRecord.__table__.foreign_keys:
        assert fk.ondelete == "RESTRICT"
    assert "exit_record" in SfpAdmission.__mapper__.relationships


def test_stage11_exit_requests_reject_identity_lifecycle_and_derived_fields():
    forbidden = {
        "patient_id",
        "episode_id",
        "component_enrollment_id",
        "service_location_id",
        "sfp_admission_id",
        "actor_user_id",
        "admission_date",
        "enrollment_status",
        "episode_status",
        "ended_on",
    }
    assert not forbidden & set(SfpExitCreate.model_fields)
    assert not forbidden & set(SfpExitCorrection.model_fields)
    assert SfpExitCreate.model_config["extra"] == "forbid"
    assert SfpExitCorrection.model_config["extra"] == "forbid"
