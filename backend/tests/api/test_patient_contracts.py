from uuid import uuid4


async def test_patient_openapi_auth_no_store_and_no_extra_domains(client):
    schema = (await client.get("/openapi.json")).json()
    selected = {
        path: methods
        for path, methods in schema["paths"].items()
        if path.startswith("/api/v1/patients")
    }
    assert sum(map(len, selected.values())) == 12
    assert "/api/v1/caregivers" not in schema["paths"]
    for path, methods in selected.items():
        assert "delete" not in methods
        for method, operation in methods.items():
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert {"401", "403"} <= set(operation["responses"])
            if path != "/api/v1/patients/{patient_id}/cmam-episodes":
                assert "409" in operation["responses"]
            url = path.replace("{patient_id}", str(uuid4())).replace("{caregiver_id}", str(uuid4()))
            response = await client.request(method, url, json={})
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
    for name in [
        "PatientSummary",
        "PatientDetail",
        "CaregiverView",
        "PatientCreate",
        "PatientPatch",
    ]:
        fields = schema["components"]["schemas"][name]["properties"]
        assert not any("normalized" in field for field in fields)
        assert not {
            "age",
            "age_months",
            "muac",
            "weight",
            "height",
            "sfp_registration_number",
        } & set(fields)
