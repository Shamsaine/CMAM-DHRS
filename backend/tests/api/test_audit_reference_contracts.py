from uuid import uuid4


async def test_audit_reference_openapi_no_destructive_operations(client):
    schema = (await client.get("/openapi.json")).json()
    selected = {
        p: operations
        for p, operations in schema["paths"].items()
        if p.startswith(("/api/v1/audit", "/api/v1/reference-data"))
    }
    assert sum(map(len, selected.values())) == 13
    for path, operations in selected.items():
        assert "delete" not in operations
        if "/audit/" in path:
            assert set(operations) == {"get"}
        for method, operation in operations.items():
            assert operation["security"] == [{"BearerAccessToken": []}]
            assert "403" in operation["responses"]
            url = (
                path.replace("{event_id}", str(uuid4()))
                .replace("{value_id}", str(uuid4()))
                .replace("{set_code}", "example")
            )
            response = await client.request(method, url, json={})
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
