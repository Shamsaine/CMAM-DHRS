from uuid import uuid4


async def test_cmam_routes_require_bearer_and_only_manual_close_mutates(client):
    schema = (await client.get("/openapi.json")).json()
    expected = {
        "/api/v1/cmam/components",
        "/api/v1/cmam/episodes/{episode_id}",
        "/api/v1/cmam/episodes/{episode_id}/enrollments",
        "/api/v1/patients/{patient_id}/cmam-episodes",
    }
    close = "/api/v1/cmam/episodes/{episode_id}/close"
    paths = {path for path in schema["paths"] if "/cmam" in path}
    assert paths == expected | {close}
    # Stage 15: the only CMAM mutation is the manual close; there is no reopen, PATCH or DELETE.
    assert set(schema["paths"][close]) == {"post"}
    assert schema["paths"][close]["post"]["security"] == [{"BearerAccessToken": []}]
    response = await client.post(close.replace("{episode_id}", str(uuid4())), json={})
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    for path in expected:
        operations = schema["paths"][path]
        assert set(operations) == {"get"}
        assert operations["get"]["security"] == [{"BearerAccessToken": []}]
        url = path.replace("{episode_id}", str(uuid4())).replace("{patient_id}", str(uuid4()))
        response = await client.get(url)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"


def test_cmam_models_have_only_programme_lifecycle_fields():
    from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent

    component = set(ProgrammeComponent.__table__.columns.keys())
    episode = set(CmamEpisode.__table__.columns.keys())
    enrollment = set(ComponentEnrollment.__table__.columns.keys())
    assert component >= {"id", "code", "name", "description", "is_system", "is_active"}
    assert episode >= {
        "id",
        "patient_id",
        "opened_on",
        "opened_location_id",
        "opened_by_user_id",
        "closed_on",
        "closed_by_user_id",
    }
    assert enrollment >= {
        "id",
        "episode_id",
        "component_id",
        "service_location_id",
        "enrolled_on",
        "enrolled_by_user_id",
        "ended_on",
        "ended_by_user_id",
    }
    forbidden = {
        "muac",
        "weight",
        "height",
        "wfh",
        "oedema",
        "appetite",
        "medication",
        "ration",
        "sfp_registration_number",
        "component_registration_number",
        "entry_category",
        "exit_category",
        "admission_criteria",
        "treatment",
    }
    assert not (forbidden & (component | episode | enrollment))
