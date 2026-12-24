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
            # Removed with D6 (Stage 15): the earlier card's visit columns.
            "week_number",
            "anaemia_palmar_pallor_as_recorded",
            "skin_infection",
            "action_needed",
            "other_medication",
            "wfh_as_recorded",
        }
        & columns
    )
    targets = {fk.parent.name: (fk.target_fullname, fk.ondelete) for fk in table.foreign_keys}
    assert targets["otp_admission_id"] == ("otp_admissions.id", "RESTRICT")
    for column in ("bilateral_pitting_oedema_id", "rutf_test_id", "visit_outcome_id"):
        assert targets[column] == ("reference_values.id", "RESTRICT")
    # Neither the visit number nor the date is unique: several columns may share them.
    assert not [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert not [index for index in table.indexes if index.unique]
    assert table.c.visit_date.nullable is False
    # The Nigerian card ticks palmar pallor / anaemia and superficial infection.
    assert isinstance(table.c.palmar_pallor_anaemia.type, Boolean)
    assert isinstance(table.c.superficial_infection.type, Boolean)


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
    body = OtpVisitCreate(visit_date="2025-03-03", visit_number=30, temperature_c="37.5")
    assert body.visit_number == 30 and body.temperature_c == Decimal("37.5")
    for invalid in (
        {"visit_number": 0},
        {"visit_number": -1},
        {"visit_number": "1"},
        {"week_number": 1},
        {"wfh_as_recorded": "-2.9"},
        {"temperature_c": "nan"},
        {"temperature_c": "37.55"},
        {"muac_mm": -1},
        {"muac_mm": "117"},
        {"muac_cm": "11.7"},
        {"anaemia_palmar_pallor_as_recorded": "Faint"},
        {"palmar_pallor_anaemia": "maybe"},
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


def test_nigerian_mapping_keeps_the_legend_and_records_d6():
    mapping = (SOURCE_FORMS / "NG-OTP-Card-Annex6-mapping.md").read_text(encoding="utf-8")
    for label in ("A = Absent", "X = Died", "R = Recovered", "NR = Non-recovered", "D6"):
        assert label in mapping
    # Stage 15 (D6): the table of earlier-card fields gave way to a one-paragraph note.
    assert "Ethiopian-card fields with no Nigerian equivalent" not in mapping
    assert not (SOURCE_FORMS / "OTP-Follow-up-Stage13-mapping.md").exists()
