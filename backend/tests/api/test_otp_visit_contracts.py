import hashlib
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import Boolean, UniqueConstraint

from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.otp.models import OtpFollowUpVisit
from cmam_dhrs.modules.otp.visit_schemas import (
    VISIT_REFERENCE_FIELDS,
    OtpVisitCorrection,
    OtpVisitCreate,
)
from cmam_dhrs.modules.otp.visits import VISIT_REFERENCES

SOURCE_FORMS = Path(__file__).resolve().parents[3] / "docs" / "source_forms"
PDF_SHA256 = "9121404a35dfc01240da96c0db232af1528d64ccbefac6d2d0be35669c44e91d"
ROUTES = {
    "/api/v1/otp/admissions/{admission_id}/visits": {"get", "post"},
    "/api/v1/otp/visits/{visit_id}": {"get", "patch"},
}


@pytest.mark.asyncio
async def test_visit_routes_are_authenticated_and_have_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    for path, methods in ROUTES.items():
        assert set(schema["paths"][path]) == methods
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403", "404", "409"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4())).replace("{visit_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
    parameters = {
        p["name"]
        for p in schema["paths"]["/api/v1/otp/admissions/{admission_id}/visits"]["get"][
            "parameters"
        ]
    }
    # The project's query-model pattern documents filters as one model parameter (as for the
    # SFP and OTP admission lists); runtime filtering is exercised in the integration tests.
    assert {"page", "page_size", "filters"} <= parameters
    filters = schema["components"]["schemas"]["OtpVisitFilters"]["properties"]
    assert set(filters) == {"visit_date_from", "visit_date_to"}
    assert "q" not in parameters and "name" not in parameters


def test_visit_table_belongs_to_admission_without_duplicated_linkage():
    table = OtpFollowUpVisit.__table__
    columns = set(table.columns.keys())
    assert (
        not {
            "patient_id",
            "episode_id",
            "component_enrollment_id",
            "service_location_id",
            "next_visit_date",
            "is_final",
            "weight_gain",
            "muac_cm",
        }
        & columns
    )
    targets = {fk.parent.name: (fk.target_fullname, fk.ondelete) for fk in table.foreign_keys}
    assert targets["otp_admission_id"] == ("otp_admissions.id", "RESTRICT")
    for column in ("bilateral_pitting_oedema_id", "rutf_test_id", "visit_outcome_id"):
        assert targets[column] == ("reference_values.id", "RESTRICT")
    # Neither the week marker nor the date is unique: several columns may share them.
    assert not [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert not [index for index in table.indexes if index.unique]
    assert table.c.visit_date.nullable is False
    # The form gives no Y/N for anaemia / palmar pallor, so it is not a boolean.
    assert not isinstance(table.c.anaemia_palmar_pallor_as_recorded.type, Boolean)


def test_requests_reject_linkage_and_only_require_visit_date():
    forbidden = {
        "otp_admission_id",
        "patient_id",
        "component_enrollment_id",
        "episode_id",
        "actor_user_id",
        "status",
        "ended_on",
    }
    assert not forbidden & set(OtpVisitCreate.model_fields)
    assert not forbidden & set(OtpVisitCorrection.model_fields)
    assert OtpVisitCreate.model_config["extra"] == "forbid"
    assert OtpVisitCorrection.model_config["extra"] == "forbid"
    required = {name for name, f in OtpVisitCreate.model_fields.items() if f.is_required()}
    assert required == {"visit_date"}
    assert set(VISIT_REFERENCES) == set(VISIT_REFERENCE_FIELDS)
    body = OtpVisitCreate(visit_date="2025-03-03", week_number=30, temperature_c="37.5")
    assert body.week_number == 30 and body.temperature_c == Decimal("37.5")
    for invalid in (
        {"week_number": -1},
        {"week_number": "1"},
        {"temperature_c": "nan"},
        {"temperature_c": "37.55"},
        {"muac_mm": -1},
        {"muac_mm": "117"},
        {"muac_cm": "11.7"},
        {"anaemia_palmar_pallor_as_recorded": False},
    ):
        with pytest.raises(ValidationError):
            OtpVisitCreate(visit_date="2025-03-03", **invalid)


def test_visit_permissions_and_events_are_registered():
    assert {code for code in PERMISSIONS if code.startswith("otp.visits.")} == {
        "otp.visits.read",
        "otp.visits.create",
        "otp.visits.correct",
    }
    assert EventCode.OTP_VISIT_CREATED == "OTP.VISIT_CREATED"
    assert EventCode.OTP_VISIT_CORRECTED == "OTP.VISIT_CORRECTED"


def test_source_form_is_unchanged_and_mapping_preserves_the_legend():
    pdf = SOURCE_FORMS / "OTP-Treatment-and-Follow-up.pdf"
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == PDF_SHA256
    mapping = (SOURCE_FORMS / "OTP-Follow-up-Stage13-mapping.md").read_text(encoding="utf-8")
    for label in (
        "OK = Continue",
        "DF = Defaulter",
        "Defaulter (Absent for 2 consecutive visits and confirmed by a home visit)",
        "HV = Home visit",
        "Week: ADM (=0), 1-16",
        "Anaemia / palmar pallor",
    ):
        assert label in mapping
    assert (SOURCE_FORMS / "OTP-Treatment-and-Follow-up-mapping.md").exists()
