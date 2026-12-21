import hashlib
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import UniqueConstraint

from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.otp.models import OtpAdmission
from cmam_dhrs.modules.otp.schemas import (
    REFERENCE_FIELDS,
    OtpAdmissionCorrection,
    OtpAdmissionCreate,
)
from cmam_dhrs.modules.otp.service import REFERENCES

SOURCE_FORMS = Path(__file__).resolve().parents[3] / "docs" / "source_forms"
PDF_SHA256 = "9121404a35dfc01240da96c0db232af1528d64ccbefac6d2d0be35669c44e91d"


@pytest.mark.asyncio
async def test_otp_routes_are_authenticated_scoped_and_have_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    routes = {
        "/api/v1/otp/admissions": {"get", "post"},
        "/api/v1/otp/admissions/{admission_id}": {"get", "patch"},
    }
    for path, methods in routes.items():
        assert set(schema["paths"][path]) == methods
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403", "404", "409"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
    # Stage 13 adds the follow-up visit routes and Stage 14 the assessment and treatment
    # routes; nothing else is under /otp/.
    visit_routes = {"/api/v1/otp/admissions/{admission_id}/visits", "/api/v1/otp/visits/{visit_id}"}
    stage14_routes = {
        "/api/v1/otp/admissions/{admission_id}/assessment",
        "/api/v1/otp/admissions/{admission_id}/treatments",
        "/api/v1/otp/treatments/{treatment_id}",
    }
    assert not [
        path
        for path in schema["paths"]
        if path.startswith("/api/v1/otp/")
        and path not in set(routes) | visit_routes | stage14_routes
    ]
    list_parameters = {
        p["name"] for p in schema["paths"]["/api/v1/otp/admissions"]["get"]["parameters"]
    }
    assert {"page", "page_size"} <= list_parameters
    assert "q" not in list_parameters and "name" not in list_parameters


def test_otp_admission_table_is_enrollment_owned_without_identity_duplication():
    columns = set(OtpAdmission.__table__.columns.keys())
    assert (
        not {
            "patient_id",
            "episode_id",
            "service_location_id",
            "admission_date",
            "first_name",
            "last_name",
            "sex",
            "date_of_birth",
            "region",
            "woreda",
            "kebele",
            "muac_cm",
        }
        & columns
    )
    # Stage 14: MUAC in whole millimetres; WFH value + standard and the Nigerian entry
    # category are recorded as on the Nigerian card (never derived).
    assert {
        "component_enrollment_id",
        "form_version",
        "muac_mm",
        "wfh_as_recorded",
        "wfh_value",
        "wfh_reference_standard",
        "entry_category_id",
        "age_months",
    } <= columns
    unique = [
        {column.name for column in constraint.columns}
        for constraint in OtpAdmission.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    assert unique == [{"component_enrollment_id"}]
    targets = {
        fk.parent.name: (fk.target_fullname, fk.ondelete)
        for fk in OtpAdmission.__table__.foreign_keys
    }
    assert targets["component_enrollment_id"] == ("component_enrollments.id", "RESTRICT")
    for column in (
        "referral_source_id",
        "admission_type_id",
        "admission_route_id",
        "bilateral_pitting_oedema_id",
    ):
        assert targets[column] == ("reference_values.id", "RESTRICT")


def test_requests_reject_linkage_lifecycle_and_derived_fields():
    forbidden = {
        "component_enrollment_id",
        "episode_id",
        "actor_user_id",
        "enrolled_on",
        "ended_on",
        "status",
        "sfp_registration_number",
    }
    assert not forbidden & set(OtpAdmissionCreate.model_fields)
    assert not (forbidden | {"patient_id", "service_location_id", "admission_date"}) & set(
        OtpAdmissionCorrection.model_fields
    )
    assert OtpAdmissionCreate.model_config["extra"] == "forbid"
    assert OtpAdmissionCorrection.model_config["extra"] == "forbid"
    assert set(REFERENCES) == set(REFERENCE_FIELDS)


def test_measurements_keep_source_units_and_are_not_derived():
    body = OtpAdmissionCreate(
        patient_id=uuid4(),
        service_location_id=uuid4(),
        admission_date="2025-03-03",
        muac_mm=115,
        wfh_as_recorded="70%",
    )
    assert body.muac_mm == 115
    assert body.form_version == "ng_fmoh_2010_annex6_otp_card"
    assert body.wfh_as_recorded == "70%"
    assert body.admission_criterion_muac is False
    for invalid in (
        {"muac_mm": "115"},
        {"muac_mm": 11.5},
        {"muac_mm": -1},
        {"muac_cm": "11.5"},
        {"weight_kg": "nan"},
        {"age_months": "12"},
        {"wfh_value": "-2.5"},
    ):
        with pytest.raises(ValidationError):
            OtpAdmissionCreate(
                patient_id=uuid4(),
                service_location_id=uuid4(),
                admission_date="2025-03-03",
                **invalid,
            )


def test_otp_permissions_and_events_are_registered():
    assert {code for code in PERMISSIONS if code.startswith("otp.admissions.")} == {
        "otp.admissions.read",
        "otp.admissions.create",
        "otp.admissions.correct",
    }
    assert EventCode.OTP_ADMISSION_CREATED == "OTP.ADMISSION_CREATED"
    assert EventCode.OTP_ADMISSION_CORRECTED == "OTP.ADMISSION_CORRECTED"


def test_source_form_is_preserved_with_its_mapping():
    pdf = SOURCE_FORMS / "OTP-Treatment-and-Follow-up.pdf"
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == PDF_SHA256
    mapping = (SOURCE_FORMS / "OTP-Treatment-and-Follow-up-mapping.md").read_text(encoding="utf-8")
    for label in ("Region", "Woreda", "Kebele", "DF", "Non-responder", "Week: ADM (=0), 1 to 16"):
        assert label in mapping
