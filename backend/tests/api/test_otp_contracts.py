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
# Stage 15 (D6): the earlier card's source files were deleted; the last commit holding them.
REMOVED_SOURCES = (
    "OTP-Treatment-and-Follow-up.pdf",
    "OTP-Treatment-and-Follow-up-mapping.md",
    "OTP-Follow-up-Stage13-mapping.md",
)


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
    # Stage 15: exit, admissions history and read-only guidance; no DELETE anywhere.
    stage15_routes = {
        "/api/v1/otp/admissions/{admission_id}/exit": {"get", "post"},
        "/api/v1/otp/exits/{exit_id}": {"get", "patch"},
        "/api/v1/otp/patients/{patient_id}/admissions-history": {"get"},
        "/api/v1/otp/guidance/exit": {"get"},
        "/api/v1/otp/guidance/readmission": {"get"},
    }
    # Stage 16: transfer and refusal from an OTP admission, and transfer guidance. The other
    # transfer routes live under /api/v1/transfers.
    stage16_routes = {
        "/api/v1/otp/admissions/{admission_id}/transfers": {"post"},
        "/api/v1/otp/admissions/{admission_id}/transfer-refusals": {"post"},
        "/api/v1/otp/guidance/transfer": {"get"},
    }
    # Stage 17: absences, attendance, the follow-up list, home visits, defaulters, death
    # reports and follow-up guidance; still no DELETE.
    stage17_routes = {
        "/api/v1/otp/admissions/{admission_id}/absences": {"post"},
        "/api/v1/otp/admissions/{admission_id}/attendance": {"get"},
        "/api/v1/otp/follow-up-list": {"get"},
        "/api/v1/otp/admissions/{admission_id}/home-visits": {"get", "post"},
        "/api/v1/otp/home-visits": {"get"},
        "/api/v1/otp/home-visits/{home_visit_id}": {"get", "patch"},
        "/api/v1/otp/home-visits/{home_visit_id}/result": {"post"},
        "/api/v1/otp/home-visits/{home_visit_id}/cancel": {"post"},
        "/api/v1/otp/defaulters": {"get"},
        "/api/v1/otp/exits/{exit_id}/death-report": {"post", "patch"},
        "/api/v1/otp/exits/{exit_id}/death-report/withdraw": {"post"},
        "/api/v1/otp/guidance/follow-up": {"get"},
    }
    # Stage 18: read-only weight-for-height lookup and advisory warnings.
    stage18_routes = {
        "/api/v1/otp/weight-for-height": {"get"},
        "/api/v1/otp/admissions/{admission_id}/warnings": {"get"},
    }
    for path, methods in {
        **stage15_routes,
        **stage16_routes,
        **stage17_routes,
        **stage18_routes,
    }.items():
        assert set(schema["paths"][path]) == methods, path
        for method in methods:
            assert schema["paths"][path][method]["security"] == [{"BearerAccessToken": []}]
    assert not [
        path
        for path in schema["paths"]
        if path.startswith("/api/v1/otp/")
        and path
        not in set(routes)
        | visit_routes
        | stage14_routes
        | set(stage15_routes)
        | set(stage16_routes)
        | set(stage17_routes)
        | set(stage18_routes)
    ]
    assert not [
        path for path, item in schema["paths"].items() if "delete" in item and "/otp/" in path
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
            # Removed with D6 (Stage 15): the earlier card's columns.
            "referrer_name",
            "admission_type_id",
            "admission_route_id",
            "readmission_relapse",
            "additional_information",
            "admission_criterion_other",
            "wfh_as_recorded",
        }
        & columns
    )
    # Stage 14: MUAC in whole millimetres; WFH value + standard and the Nigerian entry
    # category are recorded as on the Nigerian card (never derived).
    assert {
        "component_enrollment_id",
        "form_version",
        "muac_mm",
        "wfh_value",
        "wfh_reference_standard",
        "entry_category_id",
        "age_months",
        "previous_otp_admission_id",
    } <= columns
    unique = [
        {column.name for column in constraint.columns}
        for constraint in OtpAdmission.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    # Stage 16 adds the server-set link to the transfer that brought the child (one admission
    # per transfer).
    assert sorted(unique, key=sorted) == [{"component_enrollment_id"}, {"inbound_transfer_id"}]
    targets = {
        fk.parent.name: (fk.target_fullname, fk.ondelete)
        for fk in OtpAdmission.__table__.foreign_keys
    }
    assert targets["component_enrollment_id"] == ("component_enrollments.id", "RESTRICT")
    assert targets["inbound_transfer_id"] == ("component_transfers.id", "RESTRICT")
    for column in (
        "referral_source_id",
        "bilateral_pitting_oedema_id",
        "entry_category_id",
        "entry_subtype_id",
    ):
        assert targets[column] == ("reference_values.id", "RESTRICT")
    # Stage 15 readmission link: a self-reference that can never delete history.
    assert targets["previous_otp_admission_id"] == ("otp_admissions.id", "RESTRICT")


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
        wfh_value="-3.100",
        wfh_reference_standard="who_z_score",
    )
    assert body.muac_mm == 115
    assert body.form_version == "ng_fmoh_2010_annex6_otp_card"
    assert str(body.wfh_value) == "-3.100"
    assert body.admission_criterion_muac is False
    for invalid in (
        {"muac_mm": "115"},
        {"muac_mm": 11.5},
        {"muac_mm": -1},
        {"muac_cm": "11.5"},
        {"weight_kg": "nan"},
        {"age_months": "12"},
        {"wfh_value": "-2.5"},
        {"wfh_as_recorded": "70%"},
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


def test_removed_card_sources_are_gone_and_recorded():
    # Stage 15 (D6): the earlier card's PDF and mappings were deleted; the README says when,
    # why and in which commit they last existed.
    for name in REMOVED_SOURCES:
        assert not (SOURCE_FORMS / name).exists(), name
    readme = (SOURCE_FORMS / "README.md").read_text(encoding="utf-8")
    assert "Removed sources" in readme and "D6" in readme and "8fe71f6" in readme
    for name in REMOVED_SOURCES:
        assert name in readme
