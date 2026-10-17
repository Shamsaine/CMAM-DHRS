from uuid import uuid4


async def test_staff_access_openapi_and_authentication(client):
    schema = (await client.get("/openapi.json")).json()
    administrative = {
        path: methods
        for path, methods in schema["paths"].items()
        if path.startswith(("/api/v1/staff", "/api/v1/access"))
    }
    assert sum(len(methods) for methods in administrative.values()) == 19
    for path, methods in administrative.items():
        for method, operation in methods.items():
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert "403" in operation["responses"]
            actual = (
                path.replace("{role_id}", str(uuid4()))
                .replace("{staff_id}", str(uuid4()))
                .replace("{assignment_id}", str(uuid4()))
            )
            response = await client.request(method, actual, json={})
            assert response.status_code == 401, (method, path, response.text)
            assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
            assert response.headers["cache-control"] == "no-store"
    assert set(schema["paths"]["/api/v1/access/permissions"]) == {"get"}


async def test_admin_cors_remains_explicit(client):
    for origin, status in [("http://localhost:5173", 200), ("https://untrusted.example", 400)]:
        response = await client.options(
            "/api/v1/staff",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            },
        )
        assert response.status_code == status
        assert response.headers.get("access-control-allow-origin") != "*"
        if status == 200:
            assert response.headers["access-control-allow-credentials"] == "true"
