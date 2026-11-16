import asyncio
import importlib.util
import json
import logging
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import jwt
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from alembic import command
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.models import GlobalRoleAssignment, Permission, Role, RolePermission
from cmam_dhrs.modules.access.permissions import PERMISSIONS
from cmam_dhrs.modules.access.repository import AccessRepository
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.models import AccountStatus, AuthSession, OneTimeToken, UserAccount
from cmam_dhrs.modules.auth.service import AuthService
from cmam_dhrs.modules.staff.models import StaffProfile
from cmam_dhrs.modules.staff.schemas import StaffFields
from cmam_dhrs.modules.staff.service import StaffService

pytestmark = pytest.mark.integration
PASSWORD = "gentle river birds gather every morning"
ACCESS = "/api/v1/access"
STAFF = "/api/v1/staff"


async def login(env, email):
    response = await env.client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


async def principal(env, headers):
    async with env.database.session_factory() as db:
        return await AuthService(db, env.settings).authenticate(headers["Authorization"][7:])


@pytest.fixture
async def administrator(auth_env, account_factory):
    user = await account_factory("admin@example.com")
    async with auth_env.database.session_factory() as db:
        assignment = await AccessService(db, auth_env.settings).bootstrap(
            user.email, StaffFields(first_name="Initial", last_name="Administrator")
        )
        async with db.begin():
            staff = await db.scalar(
                select(StaffProfile).where(StaffProfile.user_account_id == user.id)
            )
    headers = await login(auth_env, user.email)
    return SimpleNamespace(
        user=user,
        staff=staff,
        assignment=assignment,
        headers=headers,
        principal=await principal(auth_env, headers),
    )


async def create_role(env, admin, code="reader", permissions=None, scope="global"):
    response = await env.client.post(
        ACCESS + "/roles",
        headers=admin.headers,
        json={
            "code": code,
            "name": code.title(),
            "scope_mode": scope,
        },
    )
    assert response.status_code == 201, response.text
    role = response.json()
    if permissions is not None:
        response = await env.client.put(
            ACCESS + f"/roles/{role['id']}/permissions",
            headers=admin.headers,
            json={"permission_codes": permissions},
        )
        assert response.status_code == 200, response.text
    return role


async def assign(env, admin, user_id, code):
    return await env.client.post(
        ACCESS + "/global-assignments",
        headers=admin.headers,
        json={"user_id": str(user_id), "role_code": code},
    )


async def create_staff(env, admin, email="worker@example.com", **extra):
    return await env.client.post(
        STAFF,
        headers=admin.headers,
        json={
            "email": email,
            "first_name": "Anne-Marie",
            "last_name": "O'Connor",
            **extra,
        },
    )


async def test_seed_bootstrap_and_access_introspection(auth_env, administrator):
    response = await auth_env.client.get(ACCESS + "/me", headers=administrator.headers)
    assert response.status_code == 200
    assert response.json()["permissions"] == sorted(PERMISSIONS)
    assert response.json()["global_roles"] == [
        {"code": "system_administrator", "name": "System Administrator"}
    ]
    for path, total in [("permissions", len(PERMISSIONS)), ("roles", 1)]:
        response = await auth_env.client.get(
            ACCESS + "/" + path, headers=administrator.headers, params={"page_size": 2}
        )
        assert response.status_code == 200 and response.json()["total"] == total
        assert len(response.json()["items"]) <= 2
    async with auth_env.database.session_factory() as db:
        with pytest.raises(ApplicationError) as exc:
            await AccessService(db, auth_env.settings).bootstrap(
                administrator.user.email, StaffFields(first_name="Again", last_name="Admin")
            )
        assert exc.value.code == "ACCESS_BOOTSTRAP_UNAVAILABLE"
        assert await AccessService(db, auth_env.settings).has_permission(
            administrator.user.id, "patients.read"
        )
        assert not await AccessService(db, auth_env.settings).has_permission(
            administrator.user.id, "patients.delete"
        )
    claims = jwt.decode(
        administrator.headers["Authorization"][7:], options={"verify_signature": False}
    )
    assert not {"roles", "permissions", "scope"} & claims.keys()


async def test_every_administrative_endpoint_denies_unprivileged_actor(
    auth_env, administrator, account_factory
):
    user = await account_factory()
    headers = await login(auth_env, user.email)
    identifier = str(uuid4())
    routes = [
        ("GET", STAFF),
        ("POST", STAFF),
        ("GET", STAFF + "/" + identifier),
        ("PATCH", STAFF + "/" + identifier),
        ("POST", STAFF + f"/{identifier}/disable"),
        ("POST", STAFF + f"/{identifier}/reactivate"),
        ("GET", ACCESS + "/permissions"),
        ("GET", ACCESS + "/roles"),
        ("POST", ACCESS + "/roles"),
        ("GET", ACCESS + f"/roles/{identifier}"),
        ("PATCH", ACCESS + f"/roles/{identifier}"),
        ("PUT", ACCESS + f"/roles/{identifier}/permissions"),
        ("GET", ACCESS + "/global-assignments"),
        ("POST", ACCESS + "/global-assignments"),
        ("POST", ACCESS + f"/global-assignments/{identifier}/revoke"),
    ]
    for method, path in routes:
        response = await auth_env.client.request(method, path, headers=headers, json={})
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "AUTHZ_PERMISSION_DENIED"
    me = await auth_env.client.get(ACCESS + "/me", headers=headers)
    assert me.status_code == 200 and me.json()["permissions"] == []


async def test_permission_changes_apply_to_existing_jwt(auth_env, administrator, account_factory):
    user = await account_factory()
    headers = await login(auth_env, user.email)
    role = await create_role(auth_env, administrator, permissions=["staff.read"])
    assignment = await assign(auth_env, administrator, user.id, role["code"])
    assert assignment.status_code == 201
    assert (await auth_env.client.get(STAFF, headers=headers)).status_code == 200
    assert (await auth_env.client.post(STAFF, headers=headers, json={})).status_code == 403
    url = ACCESS + f"/roles/{role['id']}"
    changed = await auth_env.client.put(
        url + "/permissions", headers=administrator.headers, json={"permission_codes": []}
    )
    assert changed.status_code == 200
    assert (await auth_env.client.get(STAFF, headers=headers)).status_code == 403
    await auth_env.client.put(
        url + "/permissions",
        headers=administrator.headers,
        json={"permission_codes": ["staff.read"]},
    )
    assert (await auth_env.client.get(STAFF, headers=headers)).status_code == 200
    response = await auth_env.client.patch(
        url, headers=administrator.headers, json={"is_active": False}
    )
    assert response.status_code == 200
    assert (await auth_env.client.get(STAFF, headers=headers)).status_code == 403
    await auth_env.client.patch(url, headers=administrator.headers, json={"is_active": True})
    response = await auth_env.client.post(
        ACCESS + f"/global-assignments/{assignment.json()['id']}/revoke",
        headers=administrator.headers,
        json={"reason": "Access no longer required"},
    )
    assert response.status_code == 200 and response.json()["revoked_at"]
    assert (await auth_env.client.get(STAFF, headers=headers)).status_code == 403
    replacement = await assign(auth_env, administrator, user.id, role["code"])
    assert replacement.status_code == 201 and replacement.json()["id"] != assignment.json()["id"]
    history = await auth_env.client.get(
        ACCESS + "/global-assignments",
        headers=administrator.headers,
        params={"user_id": str(user.id), "role_id": role["id"], "status": "revoked"},
    )
    assert history.json()["total"] == 1


async def test_role_permissions_atomic_and_system_role_protected(auth_env, administrator):
    role = await create_role(auth_env, administrator, permissions=["staff.read"])
    url = ACCESS + f"/roles/{role['id']}"
    response = await auth_env.client.put(
        url + "/permissions",
        headers=administrator.headers,
        json={"permission_codes": ["staff.update", "unknown.permission"]},
    )
    assert response.status_code == 400
    assert (await auth_env.client.get(url, headers=administrator.headers)).json()[
        "permission_codes"
    ] == ["staff.read"]
    response = await auth_env.client.put(
        url + "/permissions",
        headers=administrator.headers,
        json={"permission_codes": ["staff.read", "staff.read"]},
    )
    assert response.status_code == 200 and response.json()["permission_codes"] == ["staff.read"]
    admin_url = ACCESS + f"/roles/{administrator.assignment.role_id}"
    for method, path, body in [
        ("PATCH", admin_url, {"is_active": False}),
        ("PATCH", admin_url, {"scope_mode": "location"}),
        ("PUT", admin_url + "/permissions", {"permission_codes": []}),
    ]:
        response = await auth_env.client.request(
            method, path, headers=administrator.headers, json=body
        )
        assert (
            response.status_code == 409
            and response.json()["error"]["code"] == "ACCESS_SYSTEM_ROLE_PROTECTED"
        )


async def test_assignment_validation_and_role_code_uniqueness(
    auth_env, administrator, account_factory
):
    user = await account_factory()
    role = await create_role(auth_env, administrator)
    location = await create_role(auth_env, administrator, code="location_reader", scope="location")
    assert (await assign(auth_env, administrator, user.id, location["code"])).json()["error"][
        "code"
    ] == "ACCESS_ROLE_SCOPE_INVALID"
    assert (await assign(auth_env, administrator, uuid4(), role["code"])).status_code == 404
    assert (await assign(auth_env, administrator, user.id, "missing_role")).status_code == 404
    assert (await assign(auth_env, administrator, user.id, role["code"])).status_code == 201
    assert (await assign(auth_env, administrator, user.id, role["code"])).json()["error"][
        "code"
    ] == "ACCESS_ASSIGNMENT_EXISTS"
    response = await auth_env.client.patch(
        ACCESS + f"/roles/{role['id']}",
        headers=administrator.headers,
        json={"scope_mode": "location"},
    )
    assert response.status_code == 409
    await auth_env.client.patch(
        ACCESS + f"/roles/{role['id']}", headers=administrator.headers, json={"is_active": False}
    )
    assert (await assign(auth_env, administrator, user.id, role["code"])).json()["error"][
        "code"
    ] == "ACCESS_ROLE_INACTIVE"
    duplicate = await auth_env.client.post(
        ACCESS + "/roles",
        headers=administrator.headers,
        json={"code": "reader", "name": "Duplicate"},
    )
    assert duplicate.status_code == 409


async def test_staff_creation_listing_detail_and_update(auth_env, administrator):
    # Bearer administrative routes do not need the cookie-auth CSRF header.
    auth_env.client.headers.pop("X-CSRF-Guard")
    response = await create_staff(
        auth_env,
        administrator,
        "  WORKER@EXAMPLE.COM ",
        first_name="Ọlá",
        staff_identifier="EMP-1",
        job_title="System Administrator",
    )
    assert response.status_code == 201, response.text
    staff = response.json()
    assert (
        staff["email"] == "worker@example.com" and staff["account_status"] == "pending_activation"
    )
    assert "password" not in response.text and "token" not in response.text
    async with auth_env.database.session_factory() as db:
        user = await db.get(UserAccount, UUID(staff["user_account_id"]))
        assert user.password_hash is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(GlobalRoleAssignment)
                .where(GlobalRoleAssignment.user_account_id == user.id)
            )
            == 0
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(OneTimeToken)
                .where(OneTimeToken.user_id == user.id)
            )
            == 0
        )
    for filters in [
        {"search": "Ọlá"},
        {"email": "WORKER@example.com"},
        {"staff_identifier": "EMP-1"},
        {"status": "pending_activation"},
    ]:
        listed = await auth_env.client.get(
            STAFF, headers=administrator.headers, params=filters | {"page_size": 1}
        )
        assert listed.status_code == 200 and listed.json()["total"] == 1
        assert listed.json()["items"][0]["id"] == staff["id"]
    assert (
        await auth_env.client.get(
            STAFF, headers=administrator.headers, params={"page": 2, "page_size": 1}
        )
    ).json()["page"] == 2
    url = STAFF + "/" + staff["id"]
    assert (await auth_env.client.get(url, headers=administrator.headers)).json() == staff
    updated = await auth_env.client.patch(
        url,
        headers=administrator.headers,
        json={"middle_name": "Anne-Marie", "phone_number": "+44 20 1234 5678"},
    )
    assert updated.status_code == 200 and updated.json()["middle_name"] == "Anne-Marie"
    for body in [
        {"email": "changed@example.com"},
        {"role": "system_administrator"},
        {"status": "active"},
    ]:
        assert (
            await auth_env.client.patch(url, headers=administrator.headers, json=body)
        ).status_code == 422


async def test_staff_duplicates_and_atomic_rollback(auth_env, administrator, monkeypatch):
    assert (
        await create_staff(auth_env, administrator, staff_identifier="EMP-1")
    ).status_code == 201
    duplicate = await create_staff(auth_env, administrator, "WORKER@EXAMPLE.COM")
    assert duplicate.json()["error"]["code"] == "STAFF_EMAIL_EXISTS"
    duplicate = await create_staff(
        auth_env, administrator, "different@example.com", staff_identifier="EMP-1"
    )
    assert duplicate.json()["error"]["code"] == "STAFF_IDENTIFIER_EXISTS"

    # Force a failure after the account flush, proving transaction rollback of both records.
    def fail_profile(**kwargs):
        raise RuntimeError("simulated profile persistence failure")

    monkeypatch.setattr("cmam_dhrs.modules.staff.service.StaffProfile", fail_profile)
    response = await create_staff(auth_env, administrator, "rollback@example.com")
    assert response.status_code == 500
    async with auth_env.database.session_factory() as db:
        assert (
            await db.scalar(
                select(UserAccount).where(
                    UserAccount.email.in_(["different@example.com", "rollback@example.com"])
                )
            )
            is None
        )


@pytest.mark.parametrize("activate_first", [True, False])
async def test_disable_reactivate_and_session_revocation(auth_env, administrator, activate_first):
    created = (await create_staff(auth_env, administrator)).json()
    user_id = UUID(created["user_account_id"])
    async with auth_env.database.session_factory() as db:
        token = await AuthService(db, auth_env.settings).issue_activation(user_id)
    if activate_first:
        activated = await auth_env.client.post(
            "/api/v1/auth/activate", json={"token": token.get_secret_value(), "password": PASSWORD}
        )
        assert activated.status_code == 204
        headers = await login(auth_env, "worker@example.com")
        cookie = auth_env.client.cookies.get("cmam_refresh")
    url = STAFF + "/" + created["id"]
    disabled = await auth_env.client.post(
        url + "/disable", headers=administrator.headers, json={"reason": "Administrative action"}
    )
    assert disabled.status_code == 200 and disabled.json()["account_status"] == "disabled"
    assert (
        await auth_env.client.post(
            url + "/disable", headers=administrator.headers, json={"reason": "Repeat"}
        )
    ).status_code == 409
    failed_login = await auth_env.client.post(
        "/api/v1/auth/login", json={"email": "worker@example.com", "password": PASSWORD}
    )
    assert failed_login.status_code == 401
    if activate_first:
        assert (await auth_env.client.get("/api/v1/auth/me", headers=headers)).status_code == 401
        assert (
            await auth_env.client.post(
                "/api/v1/auth/refresh", headers={"Cookie": "cmam_refresh=" + cookie}
            )
        ).status_code == 401
    reactivated = await auth_env.client.post(url + "/reactivate", headers=administrator.headers)
    assert reactivated.status_code == 200
    assert reactivated.json()["account_status"] == (
        "active" if activate_first else "pending_activation"
    )
    if activate_first:
        assert (await auth_env.client.get("/api/v1/auth/me", headers=headers)).status_code == 401
        await login(auth_env, "worker@example.com")
        async with auth_env.database.session_factory() as db:
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(AuthSession)
                    .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_not(None))
                )
                == 1
            )
    else:
        assert (
            await auth_env.client.post(
                "/api/v1/auth/activate",
                json={"token": token.get_secret_value(), "password": PASSWORD},
            )
        ).status_code == 400


async def test_last_administrator_protection_and_second_admin(
    auth_env, administrator, account_factory
):
    pending = await account_factory("pending-admin@example.com", AccountStatus.PENDING)
    assert (
        await assign(auth_env, administrator, pending.id, "system_administrator")
    ).status_code == 201
    revoke = ACCESS + f"/global-assignments/{administrator.assignment.id}/revoke"
    disable = STAFF + f"/{administrator.staff.id}/disable"
    for url in [revoke, disable]:
        response = await auth_env.client.post(
            url, headers=administrator.headers, json={"reason": "Test safety"}
        )
        assert (
            response.status_code == 409
            and response.json()["error"]["code"] == "ACCESS_LAST_SYSTEM_ADMIN"
        )
    second = await account_factory("second@example.com")
    assert (
        await assign(auth_env, administrator, second.id, "system_administrator")
    ).status_code == 201
    response = await auth_env.client.post(
        disable, headers=administrator.headers, json={"reason": "Handover"}
    )
    assert response.status_code == 200
    second_headers = await login(auth_env, second.email)
    assert (
        await auth_env.client.post(
            revoke, headers=second_headers, json={"reason": "Handover completed"}
        )
    ).status_code == 200


@pytest.mark.parametrize("mixed", [False, True])
async def test_concurrent_final_admin_mutations_never_leave_zero(
    auth_env, administrator, account_factory, mixed
):
    second = await account_factory("second@example.com")
    assignment = (await assign(auth_env, administrator, second.id, "system_administrator")).json()
    second_actor = await principal(auth_env, await login(auth_env, second.email))

    async def first():
        async with auth_env.database.session_factory() as db:
            if mixed:
                return await StaffService(db, auth_env.settings).disable(
                    administrator.principal, administrator.staff.id
                )
            return await AccessService(db, auth_env.settings).revoke(
                administrator.principal, administrator.assignment.id, "Concurrent test"
            )

    async def other():
        async with auth_env.database.session_factory() as db:
            return await AccessService(db, auth_env.settings).revoke(
                second_actor, UUID(assignment["id"]), "Concurrent test"
            )

    results = await asyncio.gather(first(), other(), return_exceptions=True)
    failures = [result for result in results if isinstance(result, Exception)]
    assert len(failures) == 1 and isinstance(failures[0], ApplicationError)
    assert failures[0].code == "ACCESS_LAST_SYSTEM_ADMIN"
    async with auth_env.database.session_factory() as db:
        assert len(await AccessRepository(db).active_admin_ids()) == 1


async def test_waiting_mutation_rechecks_revoked_actor_permission(
    auth_env, administrator, account_factory
):
    user = await account_factory()
    role = await create_role(auth_env, administrator, permissions=["staff.create"])
    assignment = (await assign(auth_env, administrator, user.id, role["code"])).json()
    actor = await principal(auth_env, await login(auth_env, user.email))
    async with auth_env.database.session_factory() as db:
        await AccessService(db, auth_env.settings).revoke(
            administrator.principal, UUID(assignment["id"]), "Revoke stale authority"
        )
    from cmam_dhrs.modules.staff.schemas import StaffCreate

    async with auth_env.database.session_factory() as db:
        with pytest.raises(ApplicationError) as exc:
            await StaffService(db, auth_env.settings).create(
                actor, StaffCreate(email="new@example.com", first_name="New", last_name="Person")
            )
        assert exc.value.code == "AUTHZ_PERMISSION_DENIED"


async def test_concurrent_bootstrap_is_single_winner(auth_env, account_factory):
    users = [
        await account_factory("first@example.com"),
        await account_factory("second@example.com"),
    ]

    async def run(user):
        async with auth_env.database.session_factory() as db:
            return await AccessService(db, auth_env.settings).bootstrap(
                user.email, StaffFields(first_name="First", last_name="Admin")
            )

    results = await asyncio.gather(*(run(user) for user in users), return_exceptions=True)
    assert sum(isinstance(result, ApplicationError) for result in results) == 1
    async with auth_env.database.session_factory() as db:
        assert len(await AccessRepository(db).active_admin_ids()) == 1
        assert await db.scalar(select(func.count()).select_from(StaffProfile)) == 1


async def test_bootstrap_reuses_profile_and_credentials(auth_env, account_factory):
    user = await account_factory()
    async with auth_env.database.session_factory() as db, db.begin():
        profile = StaffProfile(user_account_id=user.id, first_name="Existing", last_name="Person")
        db.add(profile)
    async with auth_env.database.session_factory() as db:
        await AccessService(db, auth_env.settings).bootstrap(
            user.email, StaffFields(first_name="Ignored", last_name="Name")
        )
        async with db.begin():
            loaded = await db.get(StaffProfile, profile.id)
            assert loaded.first_name == "Existing"
            assert (await db.get(UserAccount, user.id)).password_hash == user.password_hash


@pytest.mark.parametrize("state", ["missing", "pending_activation", "disabled"])
async def test_bootstrap_rejects_missing_and_inactive_accounts(auth_env, account_factory, state):
    if state != "missing":
        await account_factory("unsafe@example.com", state)
    async with auth_env.database.session_factory() as db:
        with pytest.raises(ApplicationError) as exc:
            await AccessService(db, auth_env.settings).bootstrap(
                "unsafe@example.com", StaffFields(first_name="Unsafe", last_name="Bootstrap")
            )
        assert exc.value.code == "ACCESS_BOOTSTRAP_ACCOUNT_INVALID"
        async with db.begin():
            assert await db.scalar(select(func.count()).select_from(StaffProfile)) == 0
            assert await db.scalar(select(func.count()).select_from(GlobalRoleAssignment)) == 0


async def test_profile_update_identifier_conflict_and_clear(auth_env, administrator):
    first = (await create_staff(auth_env, administrator, staff_identifier="EMP-1")).json()
    second = (
        await create_staff(auth_env, administrator, "second@example.com", staff_identifier="EMP-2")
    ).json()
    url = STAFF + "/" + second["id"]
    conflict = await auth_env.client.patch(
        url,
        headers=administrator.headers,
        json={"staff_identifier": "EMP-1", "first_name": "Should rollback"},
    )
    assert conflict.status_code == 409
    unchanged = (await auth_env.client.get(url, headers=administrator.headers)).json()
    assert unchanged["first_name"] == "Anne-Marie" and unchanged["staff_identifier"] == "EMP-2"
    assert (
        await auth_env.client.patch(
            STAFF + "/" + first["id"],
            headers=administrator.headers,
            json={"staff_identifier": None},
        )
    ).status_code == 200
    assert (
        await auth_env.client.patch(
            url, headers=administrator.headers, json={"staff_identifier": "EMP-1"}
        )
    ).status_code == 200


async def test_migration_roundtrip_seed_idempotence_and_metadata(auth_env, account_factory):
    user = await account_factory()
    await auth_env.migrate("1555d647dee8", downgrade=True)
    async with auth_env.database.engine.connect() as connection:
        tables = await connection.run_sync(
            lambda c: inspect(c).get_table_names(schema=auth_env.schema)
        )
        assert set(tables) == {
            "alembic_version",
            "user_accounts",
            "auth_sessions",
            "auth_one_time_tokens",
        }
    await auth_env.migrate()
    async with auth_env.database.engine.begin() as connection:

        def verify(c):
            config = Config("alembic.ini")
            config.attributes["connection"] = c
            revision = ScriptDirectory.from_config(config).get_revision("3b7c91d04e62")
            revision.module.seed_required_data(c)
            revision.module.seed_required_data(c)
            command.check(config)

        await connection.run_sync(verify)
    async with auth_env.database.session_factory() as db:
        assert await db.get(UserAccount, user.id) is not None
        assert await db.scalar(select(func.count()).select_from(Permission)) == len(PERMISSIONS)
        assert await db.scalar(select(func.count()).select_from(Role)) == 1
        assert await db.scalar(select(func.count()).select_from(RolePermission)) == len(PERMISSIONS)


async def test_database_constraints_reject_invalid_access_records(
    auth_env, administrator, account_factory
):
    user = await account_factory()
    assert (
        await create_staff(auth_env, administrator, staff_identifier="EMP-DB")
    ).status_code == 201
    role = await create_role(auth_env, administrator, code="location_reader", scope="location")
    async with auth_env.database.session_factory() as db:
        permission = await db.scalar(select(Permission).where(Permission.code == "staff.read"))
    factories = [
        lambda: StaffProfile(
            user_account_id=user.id,
            first_name="Duplicate",
            last_name="Identifier",
            staff_identifier="EMP-DB",
        ),
        lambda: StaffProfile(
            user_account_id=administrator.user.id, first_name="Duplicate", last_name="Profile"
        ),
        lambda: Permission(code="staff.read", name="Duplicate", is_system=False),
        lambda: Role(
            code="system_administrator", name="Duplicate", scope_mode="global", is_system=True
        ),
        lambda: Role(code="bad_scope", name="Invalid", scope_mode="invalid"),
        lambda: RolePermission(
            role_id=administrator.assignment.role_id, permission_id=permission.id
        ),
        lambda: GlobalRoleAssignment(
            user_account_id=administrator.user.id, role_id=administrator.assignment.role_id
        ),
        lambda: GlobalRoleAssignment(user_account_id=user.id, role_id=UUID(role["id"])),
        lambda: GlobalRoleAssignment(
            user_account_id=uuid4(), role_id=administrator.assignment.role_id
        ),
    ]
    for factory in factories:
        async with auth_env.database.session_factory() as db:
            with pytest.raises(IntegrityError):
                async with db.begin():
                    db.add(factory())
                    await db.flush()


def script(name):
    spec = importlib.util.spec_from_file_location(name, Path("scripts") / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_real_console_workflows_and_safe_logs(auth_env, account_factory, monkeypatch, capsys):
    user = await account_factory("operator@example.com")
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if handler.formatter.__class__.__name__ == "JsonFormatter":
            monkeypatch.setattr(handler, "stream", stream)
    module = script("bootstrap_system_admin")
    monkeypatch.setattr(module, "get_settings", lambda: auth_env.settings)
    monkeypatch.setattr(module, "configure_logging", lambda level: None)
    monkeypatch.setattr(module, "Database", lambda settings: auth_env.database)
    await module.bootstrap(user.email, StaffFields(first_name="Console", last_name="Admin"))
    assert "System administrator assignment created" in capsys.readouterr().out
    headers = await login(auth_env, user.email)
    admin = SimpleNamespace(headers=headers)
    staff = (await create_staff(auth_env, admin)).json()
    issuance = script("issue_activation_token")
    monkeypatch.setattr(issuance, "get_settings", lambda: auth_env.settings)
    monkeypatch.setattr(issuance, "configure_logging", lambda level: None)
    monkeypatch.setattr(issuance, "Database", lambda settings: auth_env.database)
    await issuance.issue("worker@example.com")
    old = capsys.readouterr().out.strip()
    await issuance.issue("worker@example.com")
    token = capsys.readouterr().out.strip()
    assert len(token.split(".")) == 2 and "\n" not in token and token != old
    assert (
        await auth_env.client.post(
            "/api/v1/auth/activate", json={"token": old, "password": PASSWORD}
        )
    ).status_code == 400
    assert (
        await auth_env.client.post(
            "/api/v1/auth/activate", json={"token": token, "password": PASSWORD}
        )
    ).status_code == 204
    worker_headers = await login(auth_env, "worker@example.com")
    assert (await auth_env.client.get(ACCESS + "/me", headers=worker_headers)).json()[
        "permissions"
    ] == []
    await auth_env.client.get(STAFF, headers=worker_headers)
    await auth_env.client.patch(
        STAFF + "/" + staff["id"], headers=headers, json={"job_title": "Changed"}
    )
    await auth_env.client.post(
        STAFF + "/" + staff["id"] + "/disable", headers=headers, json={"reason": "not-for-logs"}
    )
    await auth_env.client.post(STAFF + "/" + staff["id"] + "/reactivate", headers=headers)
    role = await create_role(auth_env, admin, permissions=["staff.read"])
    await auth_env.client.patch(
        ACCESS + "/roles/" + role["id"], headers=headers, json={"name": "Changed Role"}
    )
    assignment = (await assign(auth_env, admin, staff["user_account_id"], role["code"])).json()
    await auth_env.client.post(
        ACCESS + "/global-assignments/" + assignment["id"] + "/revoke",
        headers=headers,
        json={"reason": "not-for-logs"},
    )
    captured = stream.getvalue()
    for secret in [
        PASSWORD,
        token,
        old,
        headers["Authorization"][7:],
        worker_headers["Authorization"][7:],
        user.password_hash,
        "not-for-logs",
    ]:
        assert secret not in captured
    rows = [json.loads(line) for line in captured.splitlines() if line.startswith("{")]
    events = {row["message"] for row in rows}
    assert {
        "ROLE_CREATED",
        "ROLE_UPDATED",
        "ROLE_PERMISSIONS_CHANGED",
        "GLOBAL_ROLE_REVOKED",
    } <= events
    assert {
        "STAFF_CREATED",
        "STAFF_UPDATED",
        "STAFF_ACCOUNT_DISABLED",
        "STAFF_ACCOUNT_REACTIVATED",
        "GLOBAL_ROLE_ASSIGNED",
        "AUTHZ_DENIED",
    } <= events
    created = next(row for row in rows if row["message"] == "STAFF_CREATED")
    assert created["actor_account_id"] == str(user.id) and created["target_id"] == staff["id"]
    assert created["request_id"]
