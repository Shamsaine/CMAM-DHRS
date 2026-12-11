import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, inspect, select, update
from sqlalchemy.exc import IntegrityError

from cmam_dhrs.modules.access.models import (
    GlobalRoleAssignment,
    LocationRoleAssignment,
    Permission,
    Role,
    RolePermission,
)
from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.locations.repository import LocationRepository
from cmam_dhrs.modules.staff.schemas import StaffFields

pytestmark = pytest.mark.integration
LOC = "/api/v1/locations"
ASSIGN = "/api/v1/access/location-assignments"
ROLES = "/api/v1/access/roles"
PASSWORD = "gentle river birds gather every morning"


async def request(env, method, path, headers, expected=200, **kwargs):
    response = await env.client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == expected, response.text
    return response.json()


async def login(env, email):
    body = await request(
        env, "POST", "/api/v1/auth/login", {}, json={"email": email, "password": PASSWORD}
    )
    return {"Authorization": "Bearer " + body["access_token"]}


@pytest.fixture
async def world(auth_env, account_factory):
    admin = await account_factory("admin@example.com")
    worker = await account_factory("worker@example.com")
    other = await account_factory("other@example.com")
    async with auth_env.database.session_factory() as db:
        await AccessService(db, auth_env.settings).bootstrap(
            admin.email, StaffFields(first_name="Test", last_name="Admin")
        )
    headers = await login(auth_env, admin.email)
    worker_headers = await login(auth_env, worker.email)
    nodes = {}
    for key, kind, parent in [
        ("a", "state", None),
        ("a1", "lga", "a"),
        ("a2", "lga", "a"),
        ("aw1", "ward", "a1"),
        ("aw2", "ward", "a1"),
        ("ac", "community", "aw1"),
        ("af", "facility", "ac"),
        ("afw", "facility", "aw1"),
        ("afl", "facility", "a1"),
        ("b", "state", None),
        ("b1", "lga", "b"),
        ("bw", "ward", "b1"),
        ("bc", "community", "bw"),
        ("bf", "facility", "bc"),
    ]:
        # Synthetic fixture data only. API creation is exercised explicitly below.
        async with auth_env.database.session_factory() as db, db.begin():
            node = Location(
                type=kind,
                name="Synthetic " + key,
                parent_id=UUID(nodes[parent]["id"]) if parent else None,
            )
            db.add(node)
            await db.flush()
            nodes[key] = {"id": str(node.id), "type": node.type, "code": node.code}
    return SimpleNamespace(
        env=auth_env,
        admin=admin,
        worker=worker,
        other=other,
        headers=headers,
        worker_headers=worker_headers,
        nodes=nodes,
    )


async def role(world, code="reader", permissions=None, scope="location"):
    body = await request(
        world.env,
        "POST",
        ROLES,
        world.headers,
        201,
        json={"code": code, "name": code, "scope_mode": scope},
    )
    await request(
        world.env,
        "PUT",
        ROLES + "/" + body["id"] + "/permissions",
        world.headers,
        json={"permission_codes": permissions or ["locations.read"]},
    )
    return body


async def grant(world, code="reader", node="a", user=None, headers=None, expected=201):
    return await request(
        world.env,
        "POST",
        ASSIGN,
        headers or world.headers,
        expected,
        json={
            "user_id": str(user or world.worker.id),
            "role_code": code,
            "location_id": world.nodes[node]["id"],
        },
    )


async def read(world, node, expected=200, headers=None):
    return await request(
        world.env,
        "GET",
        LOC + "/" + world.nodes[node]["id"],
        headers or world.worker_headers,
        expected,
    )


async def test_hierarchy_children_ancestors_descendants_and_optional_codes(world):
    w = world
    assert all(node["code"] is None for node in w.nodes.values())
    ancestors = await request(
        w.env, "GET", LOC + "/" + w.nodes["af"]["id"] + "/ancestors", w.headers
    )
    assert [row["id"] for row in ancestors["items"]] == [
        w.nodes[key]["id"] for key in ["a", "a1", "aw1", "ac"]
    ]
    children = await request(w.env, "GET", LOC + "/" + w.nodes["a1"]["id"] + "/children", w.headers)
    assert {row["id"] for row in children["items"]} == {
        w.nodes[key]["id"] for key in ["aw1", "aw2", "afl"]
    }
    branch = await request(w.env, "GET", LOC + "/" + w.nodes["a"]["id"] + "/descendants", w.headers)
    assert branch["total"] == 8
    async with w.env.database.session_factory() as db, db.begin():
        repo = LocationRepository(db)
        assert await repo.is_ancestor(UUID(w.nodes["a"]["id"]), UUID(w.nodes["af"]["id"]))
        assert not await repo.is_ancestor(UUID(w.nodes["b"]["id"]), UUID(w.nodes["af"]["id"]))


@pytest.mark.parametrize(
    ("kind", "parent", "expected"),
    [
        ("state", "a", 400),
        ("lga", None, 400),
        ("ward", "a", 400),
        ("community", "a1", 400),
        ("facility", "a", 400),
        ("lga", "af", 400),
        ("district", "a", 422),
        ("ward", "missing", 404),
    ],
)
async def test_invalid_hierarchy(world, kind, parent, expected):
    parent_id = (
        str(uuid4()) if parent == "missing" else world.nodes[parent]["id"] if parent else None
    )
    await request(
        world.env,
        "POST",
        LOC,
        world.headers,
        expected,
        json={"type": kind, "name": "Invalid", "parent_id": parent_id},
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "lga"},
        {"parent_id": "self"},
        {"parent_id": "descendant"},
        {"is_active": False},
        {"name": None},
        {"name": "   "},
        {"code": "  "},
        {"id": str(uuid4())},
    ],
)
async def test_structure_is_immutable_and_input_strict(world, changes):
    changes = dict(changes)
    if "parent_id" in changes:
        changes["parent_id"] = world.nodes["a" if changes["parent_id"] == "self" else "af"]["id"]
    await request(
        world.env, "PATCH", LOC + "/" + world.nodes["a"]["id"], world.headers, 422, json=changes
    )


async def test_names_codes_duplicates_and_filtering(world):
    w = world
    updated = await request(
        w.env,
        "PATCH",
        LOC + "/" + w.nodes["a"]["id"],
        w.headers,
        json={"name": "  ?ka O'Neil-State  ", "code": " tst-a "},
    )
    assert updated["name"] == "?ka O'Neil-State" and updated["code"] == "TST-A"
    for body in [{"name": "?ka o'neil-state"}, {"name": "Different", "code": "tst-a"}]:
        await request(w.env, "POST", LOC, w.headers, 409, json={"type": "state", **body})
    await request(
        w.env,
        "POST",
        LOC,
        w.headers,
        409,
        json={"type": "lga", "name": "SYNTHETIC A1", "parent_id": w.nodes["a"]["id"]},
    )
    await request(
        w.env,
        "POST",
        LOC,
        w.headers,
        201,
        json={"type": "lga", "name": "Synthetic a1", "parent_id": w.nodes["b"]["id"]},
    )
    result = await request(
        w.env,
        "GET",
        LOC,
        w.headers,
        params={
            "type": "lga",
            "parent_id": w.nodes["a"]["id"],
            "is_active": True,
            "search": "A1",
            "page_size": 1,
        },
    )
    assert result["total"] == 1 and len(result["items"]) == 1
    cleared = await request(
        w.env, "PATCH", LOC + "/" + w.nodes["a"]["id"], w.headers, json={"code": None}
    )
    assert cleared["code"] is None


@pytest.mark.parametrize(
    ("scope", "allowed", "denied"),
    [
        ("a", ["a", "a1", "a2", "aw1", "aw2", "ac", "af", "afw", "afl"], ["b", "b1", "bf"]),
        ("a1", ["a1", "aw1", "ac", "af", "afl"], ["a", "a2", "b"]),
        ("aw1", ["aw1", "ac", "af", "afw"], ["a", "a1", "aw2", "afl", "bf"]),
        ("ac", ["ac", "af"], ["a", "aw1", "afw", "bf"]),
        ("af", ["af"], ["a", "ac", "afw", "bf"]),
    ],
)
async def test_downward_inheritance_and_branch_isolation(world, scope, allowed, denied):
    await role(world)
    await grant(world, node=scope)
    for key in allowed:
        await read(world, key)
    for key in denied:
        await read(world, key, 403)
    async with world.env.database.session_factory() as db:
        access = AccessService(db, world.env.settings)
        assert not await access.has_permission(world.worker.id, "locations.read")
        assert not await access.has_permission(
            world.worker.id, "unknown", UUID(world.nodes[scope]["id"])
        )
        assert await access.has_permission(
            world.worker.id, "locations.read", UUID(world.nodes[scope]["id"])
        )


async def test_filtered_counts_search_pagination_and_breadcrumbs(world):
    w = world
    await role(w)
    await grant(w, node="aw1")
    await grant(w, node="ac")  # overlapping grants must not duplicate results
    for params, total in [
        ({}, 4),
        ({"search": "Synthetic b"}, 0),
        ({"type": "facility"}, 2),
        ({"parent_id": w.nodes["b"]["id"]}, 0),
        ({"search": "%"}, 0),
    ]:
        result = await request(
            w.env, "GET", LOC, w.worker_headers, params={"page_size": 1, **params}
        )
        assert result["total"] == total and len(result["items"]) <= 1
    result = await request(
        w.env, "GET", LOC + "/" + w.nodes["af"]["id"] + "/ancestors", w.worker_headers
    )
    assert [row["id"] for row in result["items"]] == [w.nodes[key]["id"] for key in ["aw1", "ac"]]
    await request(
        w.env, "GET", LOC + "/" + w.nodes["a"]["id"] + "/descendants", w.worker_headers, 403
    )


async def test_immediate_assignment_role_permission_and_account_changes(world):
    w = world
    r = await role(w)
    await read(w, "af", 403)
    assignment = await grant(w)
    await read(w, "af")
    me = await request(w.env, "GET", "/api/v1/access/me", w.worker_headers)
    assert me["permissions"] == [] and me["global_roles"] == []
    assert me["location_scopes"][0]["assignment_id"] == assignment["id"]
    assert me["location_scopes"][0]["permissions"] == ["locations.read"]
    await request(w.env, "PATCH", ROLES + "/" + r["id"], w.headers, json={"is_active": False})
    await read(w, "af", 403)
    await request(w.env, "PATCH", ROLES + "/" + r["id"], w.headers, json={"is_active": True})
    await read(w, "af")
    await request(
        w.env,
        "PUT",
        ROLES + "/" + r["id"] + "/permissions",
        w.headers,
        json={"permission_codes": []},
    )
    await read(w, "af", 403)
    await request(
        w.env,
        "PUT",
        ROLES + "/" + r["id"] + "/permissions",
        w.headers,
        json={"permission_codes": ["locations.read"]},
    )
    await read(w, "af")
    revoked = await request(
        w.env,
        "POST",
        ASSIGN + "/" + assignment["id"] + "/revoke",
        w.headers,
        json={"reason": "Scope ended"},
    )
    assert revoked["revoked_at"] and revoked["revoked_by_user_id"] == str(w.admin.id)
    await read(w, "af", 403)
    await request(
        w.env, "PATCH", ROLES + "/" + r["id"], w.headers, 409, json={"scope_mode": "global"}
    )
    new = await grant(w)
    assert new["id"] != assignment["id"]
    async with w.env.database.session_factory() as db, db.begin():
        await db.execute(
            update(UserAccount)
            .where(UserAccount.id == w.worker.id)
            .values(status=AccountStatus.DISABLED)
        )
    await read(w, "af", 401)
    async with w.env.database.session_factory() as db:
        assert not await AccessService(db, w.env.settings).has_permission(
            w.worker.id, "locations.read", UUID(w.nodes["af"]["id"])
        )


async def test_global_override_and_scope_separation(world):
    w = world
    global_role = await role(w, "global_reader", scope="global")
    await request(
        w.env,
        "POST",
        "/api/v1/access/global-assignments",
        w.headers,
        201,
        json={"user_id": str(w.worker.id), "role_code": global_role["code"]},
    )
    for key in w.nodes:
        await read(w, key)
    await grant(w, code="global_reader", expected=409)
    await role(w)
    await request(
        w.env,
        "POST",
        "/api/v1/access/global-assignments",
        w.headers,
        409,
        json={"user_id": str(w.worker.id), "role_code": "reader"},
    )


async def test_lifecycle_preserves_authority_and_history(world):
    w = world
    await role(w)
    await grant(w, node="af")
    await request(w.env, "POST", LOC + "/" + w.nodes["a"]["id"] + "/deactivate", w.headers, 409)
    await request(w.env, "POST", LOC + "/" + w.nodes["af"]["id"] + "/deactivate", w.headers)
    assert not (await read(w, "af"))["is_active"]
    await grant(w, node="af", user=w.other.id, expected=409)
    await request(w.env, "POST", LOC + "/" + w.nodes["ac"]["id"] + "/deactivate", w.headers)
    await request(w.env, "POST", LOC + "/" + w.nodes["af"]["id"] + "/reactivate", w.headers, 409)
    await request(
        w.env,
        "POST",
        LOC,
        w.headers,
        409,
        json={"type": "facility", "name": "Inactive parent", "parent_id": w.nodes["ac"]["id"]},
    )
    await request(w.env, "POST", LOC + "/" + w.nodes["ac"]["id"] + "/reactivate", w.headers)
    await request(w.env, "POST", LOC + "/" + w.nodes["af"]["id"] + "/reactivate", w.headers)
    assert (await read(w, "af"))["is_active"]


async def test_delegation_bounds_grant_revoke_and_assignment_listing(world):
    w = world
    await role(
        w,
        "manager",
        [
            "locations.read",
            "locations.manage",
            "access.location_assignments.read",
            "access.location_assignments.manage",
        ],
    )
    await role(w)
    await role(w, "powerful", ["locations.read", "staff.deactivate"])
    await grant(w, code="manager", node="a1")
    good = await grant(w, node="aw1", user=w.other.id, headers=w.worker_headers)
    await grant(w, node="a2", user=w.other.id, headers=w.worker_headers, expected=403)
    await grant(
        w, code="powerful", node="aw1", user=w.other.id, headers=w.worker_headers, expected=403
    )
    powerful = await grant(w, code="powerful", node="aw1", user=w.other.id)
    outside = await grant(w, node="b", user=w.other.id)
    for assignment in [powerful, outside]:
        await request(
            w.env,
            "POST",
            ASSIGN + "/" + assignment["id"] + "/revoke",
            w.worker_headers,
            403,
            json={"reason": "Unauthorized"},
        )
    await request(
        w.env,
        "POST",
        ASSIGN + "/" + good["id"] + "/revoke",
        w.worker_headers,
        json={"reason": "Allowed"},
    )
    visible = await request(
        w.env,
        "GET",
        ASSIGN,
        w.worker_headers,
        params={"user_id": str(w.other.id), "status": "revoked", "page_size": 1},
    )
    assert visible["total"] == 1 and visible["items"][0]["id"] == good["id"]
    invisible = await request(
        w.env, "GET", ASSIGN, w.worker_headers, params={"location_id": w.nodes["b"]["id"]}
    )
    assert invisible["total"] == 0
    await request(
        w.env,
        "POST",
        LOC,
        w.worker_headers,
        201,
        json={"type": "ward", "name": "Managed", "parent_id": w.nodes["a1"]["id"]},
    )
    await request(
        w.env, "POST", LOC, w.worker_headers, 403, json={"type": "state", "name": "Forbidden"}
    )
    await request(
        w.env,
        "PATCH",
        LOC + "/" + w.nodes["b"]["id"],
        w.worker_headers,
        403,
        json={"name": "Forbidden"},
    )
    await request(
        w.env, "POST", LOC + "/" + w.nodes["bf"]["id"] + "/deactivate", w.worker_headers, 403
    )


async def test_concurrent_duplicate_assignment(world):
    w = world
    await role(w)
    body = {"user_id": str(w.worker.id), "role_code": "reader", "location_id": w.nodes["a"]["id"]}
    results = await asyncio.gather(
        *[w.env.client.post(ASSIGN, headers=w.headers, json=body) for _ in range(2)]
    )
    assert sorted(response.status_code for response in results) == [201, 409]


async def test_concurrent_deactivate_and_assign(world):
    w = world
    await role(w)
    assigned, deactivated = await asyncio.gather(
        w.env.client.post(
            ASSIGN,
            headers=w.headers,
            json={
                "user_id": str(w.worker.id),
                "role_code": "reader",
                "location_id": w.nodes["af"]["id"],
            },
        ),
        w.env.client.post(LOC + "/" + w.nodes["af"]["id"] + "/deactivate", headers=w.headers),
    )
    assert deactivated.status_code == 200
    assert assigned.status_code in (201, 409)
    await read(w, "af", 200 if assigned.status_code == 201 else 403)


@pytest.mark.parametrize(
    "violation",
    [
        "type",
        "root",
        "self",
        "name",
        "code",
        "parent_fk",
        "duplicate_name",
        "duplicate_code",
        "assignment_scope",
        "assignment_location",
        "assignment_user",
        "assignment_duplicate",
    ],
)
async def test_database_integrity(world, violation):
    w = world
    r = await role(w)
    await grant(w)
    async with w.env.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            async with db.begin():
                if violation.startswith("assignment"):
                    kwargs = {
                        "user_account_id": w.worker.id,
                        "role_id": UUID(r["id"]),
                        "location_id": UUID(w.nodes["a"]["id"]),
                    }
                    if violation == "assignment_scope":
                        kwargs["role_id"] = await db.scalar(
                            select(Role.id).where(Role.code == "system_administrator")
                        )
                    if violation == "assignment_location":
                        kwargs["location_id"] = uuid4()
                    if violation == "assignment_user":
                        kwargs["user_account_id"] = uuid4()
                    db.add(LocationRoleAssignment(**kwargs))
                else:
                    identifier = uuid4()
                    kwargs = {"id": identifier, "type": "state", "name": "New"}
                    if violation == "type":
                        kwargs["type"] = "unknown"
                    if violation == "root":
                        kwargs["type"] = "ward"
                    if violation == "self":
                        kwargs.update(type="lga", parent_id=identifier)
                    if violation == "name":
                        kwargs["name"] = " "
                    if violation == "code":
                        kwargs["code"] = " lowercase "
                    if violation == "parent_fk":
                        kwargs.update(type="lga", parent_id=uuid4())
                    if violation == "duplicate_name":
                        kwargs["name"] = " SYNTHETIC A "
                    if violation == "duplicate_code":
                        await db.execute(
                            update(Location)
                            .where(Location.id == UUID(w.nodes["a"]["id"]))
                            .values(code="TEST")
                        )
                        kwargs["code"] = "TEST"
                    db.add(Location(**kwargs))
                await db.flush()


async def test_stage4_migration_roundtrip_and_idempotent_seed(world):
    w = world
    migration_path = Path("alembic/versions/4d82a91e7c06_location_hierarchy_scoped_access.py")
    spec = importlib.util.spec_from_file_location("stage4_migration", migration_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.down_revision == "3b7c91d04e62"
    async with w.env.database.engine.begin() as connection:
        await connection.run_sync(module.seed_required_data)
        await connection.run_sync(module.seed_required_data)
    await w.env.migrate("3b7c91d04e62", downgrade=True)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == 9
        assert await db.get(UserAccount, w.admin.id)
        assert await db.scalar(select(func.count()).select_from(GlobalRoleAssignment)) == 1
    await w.env.migrate()
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(select(func.count()).select_from(Permission)) == len(PERMISSIONS)
        assert await db.scalar(select(func.count()).select_from(RolePermission)) == len(PERMISSIONS)
        assert await db.scalar(select(func.count()).select_from(Location)) == 0
    async with w.env.database.engine.begin() as connection:

        def check(sync):
            tables = inspect(sync).get_table_names()
            assert "locations" in tables and "location_role_assignments" in tables

        await connection.run_sync(check)


async def test_create_every_valid_hierarchy_via_api(world):
    w = world
    created = {}
    for key, kind, parent in [
        ("state", "state", None),
        ("lga", "lga", "state"),
        ("ward", "ward", "lga"),
        ("community", "community", "ward"),
        ("fc", "facility", "community"),
        ("fw", "facility", "ward"),
        ("fl", "facility", "lga"),
    ]:
        created[key] = await request(
            w.env,
            "POST",
            LOC,
            w.headers,
            201,
            json={
                "type": kind,
                "name": "API " + key,
                "parent_id": created[parent]["id"] if parent else None,
            },
        )


async def test_role_deactivation_during_assignment(world):
    w = world
    r = await role(w)
    assigned, deactivated = await asyncio.gather(
        w.env.client.post(
            ASSIGN,
            headers=w.headers,
            json={
                "user_id": str(w.worker.id),
                "role_code": "reader",
                "location_id": w.nodes["a"]["id"],
            },
        ),
        w.env.client.patch(ROLES + "/" + r["id"], headers=w.headers, json={"is_active": False}),
    )
    assert deactivated.status_code == 200
    assert assigned.status_code in (201, 409)
    await read(w, "af", 403)


async def test_concurrent_duplicate_location_creation(world):
    w = world
    body = {"type": "lga", "name": "Concurrent child", "parent_id": w.nodes["a"]["id"]}
    responses = await asyncio.gather(
        *[w.env.client.post(LOC, headers=w.headers, json=body) for _ in range(2)]
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
