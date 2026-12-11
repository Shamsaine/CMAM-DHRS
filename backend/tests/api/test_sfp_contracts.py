from uuid import uuid4


async def test_sfp_admission_routes_are_authenticated_and_scoped(client):
    schema = (await client.get("/openapi.json")).json()
    collection = "/api/v1/sfp/admissions"
    detail = "/api/v1/sfp/admissions/{admission_id}"
    assert set(schema["paths"][collection]) == {"get", "post"}
    assert set(schema["paths"][detail]) == {"get", "patch"}
    for path, methods in ((collection, ("get", "post")), (detail, ("get", "patch"))):
        for method in methods:
            operation = schema["paths"][path][method]
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403"} <= set(operation["responses"])
            url = path.replace("{admission_id}", str(uuid4()))
            response = await client.request(method, url, json={} if method != "get" else None)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
        assert "delete" not in schema["paths"][path]


def test_sfp_admission_is_separate_and_contains_only_admission_fields():
    from cmam_dhrs.modules.sfp.models import SfpAdmission

    columns = set(SfpAdmission.__table__.columns.keys())
    assert {
        "id",
        "component_enrollment_id",
        "sfp_registration_number",
        "entry_category_id",
        "age_at_admission",
        "weight_kg",
        "height_cm",
        "muac_mm",
        "wfh_value",
        "wfh_reference_standard",
        "community",
        "community_leader_name",
        "caregiver_relationship_id",
        "created_at",
        "updated_at",
    } <= columns
    assert not {"patient_id", "episode_id", "service_location_id"} & columns
    patient_fields = set(
        __import__(
            "cmam_dhrs.modules.patients.models", fromlist=["Patient"]
        ).Patient.__table__.columns.keys()
    )
    assert (
        not {"sfp_registration_number", "entry_category_id", "muac_mm", "weight_kg"}
        & patient_fields
    )


def test_sfp_request_schemas_do_not_allow_patient_identity_or_lifecycle_fields():
    from cmam_dhrs.modules.sfp.schemas import SfpAdmissionCorrection, SfpAdmissionCreate

    create_fields = set(SfpAdmissionCreate.model_fields)
    correction_fields = set(SfpAdmissionCorrection.model_fields)
    assert {"patient_id", "service_location_id", "admission_date"} <= create_fields
    assert "patient_id" not in correction_fields
    forbidden = {
        "first_name",
        "middle_name",
        "last_name",
        "sex_code",
        "date_of_birth",
        "registration_location_id",
        "episode_id",
        "component_enrollment_id",
        "service_location_id",
        "admission_date",
    }
    assert not forbidden & correction_fields
    assert set(SfpAdmissionCreate.model_fields["entry_category_code"].annotation.__args__) == {
        "direct_new_admission",
        "referral_from_inpatient_or_outpatient_care",
        "referral_from_other_sfp_site",
        "readmission_after_defaulting",
    }
