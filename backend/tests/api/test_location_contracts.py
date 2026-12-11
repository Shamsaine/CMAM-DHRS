from uuid import uuid4


async def test_location_openapi_authentication_and_no_delete(client):
    schema = (await client.get("/openapi.json")).json()
    paths = {
        path: methods
        for path, methods in schema["paths"].items()
        if path.startswith("/api/v1/locations")
    }
    assert sum(map(len, paths.values())) == 9
    for path, methods in paths.items():
        assert "delete" not in methods
        for method, operation in methods.items():
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert "403" in operation["responses"]
            response = await client.request(
                method, path.replace("{location_id}", str(uuid4())), json={}
            )
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
