import asyncio
import json
import logging
from datetime import timedelta
from io import StringIO
from uuid import UUID

import httpx
import pytest
from sqlalchemy import delete, func, inspect, select, update
from sqlalchemy.exc import IntegrityError

from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.models import AccountStatus, AuthSession, OneTimeToken, UserAccount
from cmam_dhrs.modules.auth.rate_limit import LoginThrottle
from cmam_dhrs.modules.auth.service import AuthService
from cmam_dhrs.modules.auth.tokens import parse_opaque_token
from cmam_dhrs.shared.datetime import utc_now

PASSWORD = "gentle river birds gather every morning"
PREFIX = "/api/v1/auth"
pytestmark = pytest.mark.integration


async def login(env, email="user@example.com", password=PASSWORD):
    return await env.client.post(PREFIX + "/login", json={"email": email, "password": password})


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["access_token"]}


async def pending(env, email="pending@example.com"):
    async with env.database.session_factory() as db:
        return await AuthService(db, env.settings).create_pending_account(email)


async def test_successful_login_and_me(auth_env, account_factory):
    user = await account_factory()
    response = await login(auth_env, "  USER@EXAMPLE.COM  ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["email"] == "user@example.com"
    assert body["expires_in"] == 900 and body["token_type"] == "bearer"
    assert "password_hash" not in response.text and PASSWORD not in response.text
    cookie = auth_env.client.cookies.get(auth_env.settings.auth_cookie_name)
    identifier, secret = parse_opaque_token(cookie)
    async with auth_env.database.session_factory() as db:
        session = await db.get(AuthSession, identifier)
        account = await db.get(UserAccount, user.id)
        assert secret not in session.refresh_token_hash and cookie not in session.refresh_token_hash
        assert len(session.refresh_token_hash) == 64
        assert (
            account.password_hash.startswith("$argon2id$") and PASSWORD not in account.password_hash
        )
        assert account.last_login_at is not None
    me = await auth_env.client.get(PREFIX + "/me", headers=bearer(response))
    assert me.status_code == 200 and me.json()["id"] == str(user.id)
    assert "password" not in me.text
    header = response.headers["set-cookie"]
    assert "HttpOnly" in header and "SameSite=strict" in header and "Secure" not in header


async def test_generic_login_failure(auth_env, account_factory):
    await account_factory()
    await account_factory("pending@example.com", AccountStatus.PENDING)
    await account_factory("disabled@example.com", AccountStatus.DISABLED)
    errors = []
    for email, password in [
        ("unknown@example.com", PASSWORD),
        ("user@example.com", "wrong-password"),
        ("pending@example.com", PASSWORD),
        ("disabled@example.com", PASSWORD),
    ]:
        response = await login(auth_env, email, password)
        assert response.status_code == 401
        error = response.json()["error"]
        error.pop("request_id")
        errors.append(error)
    assert all(error == errors[0] for error in errors)
    assert errors[0]["message"] == "Invalid email or password."


async def test_normalization_uniqueness_and_database_constraint(auth_env):
    account, _ = await pending(auth_env, "  Mixed@Example.com ")
    assert account.email == "mixed@example.com"
    with pytest.raises(AuthError) as exc:
        await pending(auth_env, "MIXED@example.com")
    assert exc.value.status_code == 409
    for email in ("mixed@example.com", "MIXED@example.com", " mixed@example.com "):
        async with auth_env.database.session_factory() as db:
            with pytest.raises(IntegrityError):
                async with db.begin():
                    db.add(UserAccount(email=email, status=AccountStatus.PENDING))
                    await db.flush()


async def test_login_rehash_persisted(auth_env, account_factory):
    from pwdlib import PasswordHash
    from pwdlib.hashers.argon2 import Argon2Hasher

    user = await account_factory()
    old = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),)).hash(PASSWORD)
    async with auth_env.database.session_factory() as db, db.begin():
        await db.execute(
            update(UserAccount).where(UserAccount.id == user.id).values(password_hash=old)
        )
    assert (await login(auth_env)).status_code == 200
    async with auth_env.database.session_factory() as db:
        assert (await db.get(UserAccount, user.id)).password_hash != old


async def test_refresh_rotation_and_replay_revokes(auth_env, account_factory):
    await account_factory()
    first = await login(auth_env)
    old_cookie = auth_env.client.cookies.get(auth_env.settings.auth_cookie_name)
    refreshed = await auth_env.client.post(PREFIX + "/refresh")
    assert refreshed.status_code == 200
    new_cookie = auth_env.client.cookies.get(auth_env.settings.auth_cookie_name)
    assert (
        new_cookie != old_cookie
        and refreshed.json()["access_token"] != first.json()["access_token"]
    )
    response = await auth_env.client.post(
        PREFIX + "/refresh", headers={"Cookie": f"cmam_refresh={old_cookie}"}
    )
    assert response.status_code == 401 and "Max-Age=0" in response.headers["set-cookie"]
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(refreshed))).status_code == 401
    assert (
        await auth_env.client.post(
            PREFIX + "/refresh", headers={"Cookie": f"cmam_refresh={new_cookie}"}
        )
    ).status_code == 401
    async with auth_env.database.session_factory() as db:
        session = await db.get(AuthSession, parse_opaque_token(old_cookie)[0])
        assert session.revoked_at and session.revoke_reason == "refresh_replay"


async def test_concurrent_refresh_has_one_winner_then_revokes(auth_env, account_factory):
    await account_factory()
    await login(auth_env)
    cookie = auth_env.client.cookies.get("cmam_refresh")

    async def refresh_once():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=auth_env.app), base_url="http://test"
        ) as client:
            return await client.post(
                PREFIX + "/refresh",
                headers={"X-CSRF-Guard": "1", "Cookie": f"cmam_refresh={cookie}"},
            )

    responses = await asyncio.gather(refresh_once(), refresh_once())
    assert sorted(r.status_code for r in responses) == [200, 401]
    winner = next(r for r in responses if r.status_code == 200)
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(winner))).status_code == 401


@pytest.mark.parametrize("kind", ["expired", "revoked", "guess", "bad_uuid", "missing"])
async def test_refresh_rejections(auth_env, account_factory, kind):
    await account_factory()
    response = await login(auth_env)
    cookie = auth_env.client.cookies.get("cmam_refresh")
    identifier, secret = parse_opaque_token(cookie)
    if kind in {"expired", "revoked"}:
        async with auth_env.database.session_factory() as db, db.begin():
            session = await db.get(AuthSession, identifier)
            if kind == "expired":
                session.created_at = utc_now() - timedelta(days=20)
                session.expires_at = utc_now() - timedelta(seconds=1)
            else:
                session.revoked_at = utc_now()
                session.revoke_reason = "test_revocation"
    if kind == "guess":
        cookie = str(identifier) + "." + "A" * 43
    if kind == "bad_uuid":
        cookie = "not-a-valid-uuid." + secret
    if kind == "missing":
        cookie = ""
    result = await auth_env.client.post(
        PREFIX + "/refresh", headers={"Cookie": f"cmam_refresh={cookie}"}
    )
    assert result.status_code == 401
    if kind in {"expired", "revoked", "guess"}:
        assert (
            await auth_env.client.get(PREFIX + "/me", headers=bearer(response))
        ).status_code == 401


async def test_logout_current_session_only(auth_env, account_factory):
    await account_factory()
    first = await login(auth_env)
    second = await login(auth_env)
    cookie = auth_env.client.cookies.get("cmam_refresh")
    response = await auth_env.client.post(PREFIX + "/logout", headers=bearer(second))
    assert response.status_code == 204 and not response.content
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(second))).status_code == 401
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(first))).status_code == 200
    assert (
        await auth_env.client.post(
            PREFIX + "/refresh", headers={"Cookie": f"cmam_refresh={cookie}"}
        )
    ).status_code == 401


async def test_logout_all_sessions(auth_env, account_factory):
    await account_factory()
    first, second = await login(auth_env), await login(auth_env)
    response = await auth_env.client.post(PREFIX + "/logout-all", headers=bearer(second))
    assert response.status_code == 204
    for login_response in (first, second):
        assert (
            await auth_env.client.get(PREFIX + "/me", headers=bearer(login_response))
        ).status_code == 401
    assert (await auth_env.client.post(PREFIX + "/refresh")).status_code == 401


async def test_disabled_account_rejected_with_old_jwt(auth_env, account_factory):
    user = await account_factory()
    response = await login(auth_env)
    async with auth_env.database.session_factory() as db, db.begin():
        await db.execute(
            update(UserAccount)
            .where(UserAccount.id == user.id)
            .values(status=AccountStatus.DISABLED)
        )
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(response))).status_code == 401
    assert (await auth_env.client.post(PREFIX + "/refresh")).status_code == 401
    assert (await login(auth_env)).status_code == 401


async def test_password_change_lifecycle(auth_env, account_factory):
    await account_factory()
    first, second = await login(auth_env), await login(auth_env)
    new = "a different peaceful evening passphrase"
    response = await auth_env.client.post(
        PREFIX + "/change-password",
        headers=bearer(second),
        json={"current_password": PASSWORD, "new_password": new},
    )
    assert response.status_code == 204 and "Max-Age=0" in response.headers["set-cookie"]
    for old in (first, second):
        assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(old))).status_code == 401
    assert (await login(auth_env)).status_code == 401
    assert (await login(auth_env, password=new)).status_code == 200


@pytest.mark.parametrize(
    "current,new,status",
    [
        ("wrong-password", "a new valid password phrase", 401),
        (PASSWORD, "short", 400),
        (PASSWORD, PASSWORD, 400),
        (None, "a new valid password phrase", 422),
    ],
)
async def test_invalid_password_change_rolls_back(auth_env, account_factory, current, new, status):
    user = await account_factory()
    response = await login(auth_env)
    original_hash = user.password_hash
    body = {"new_password": new}
    if current is not None:
        body["current_password"] = current
    result = await auth_env.client.post(
        PREFIX + "/change-password", headers=bearer(response), json=body
    )
    assert result.status_code == status
    assert (await auth_env.client.get(PREFIX + "/me", headers=bearer(response))).status_code == 200
    async with auth_env.database.session_factory() as db:
        assert (await db.get(UserAccount, user.id)).password_hash == original_hash


async def test_activation_lifecycle_and_hashed_single_use(auth_env):
    user, token = await pending(auth_env)
    raw = token.get_secret_value()
    async with auth_env.database.session_factory() as db:
        stored = await db.get(OneTimeToken, parse_opaque_token(raw)[0])
        assert stored.token_hash != raw and parse_opaque_token(raw)[1] not in stored.token_hash
    body = {"token": raw, "password": PASSWORD}
    assert (await auth_env.client.post(PREFIX + "/activate", json=body)).status_code == 204
    assert (await auth_env.client.post(PREFIX + "/activate", json=body)).status_code == 400
    assert (await login(auth_env, "pending@example.com")).status_code == 200
    async with auth_env.database.session_factory() as db:
        account = await db.get(UserAccount, user.id)
        record = await db.get(OneTimeToken, parse_opaque_token(raw)[0])
        assert (
            account.status == AccountStatus.ACTIVE
            and account.activated_at
            and account.password_changed_at
        )
        assert record.consumed_at is not None


@pytest.mark.parametrize("kind", ["expired", "consumed", "invalid", "weak", "disabled", "reissued"])
async def test_activation_rejections(auth_env, kind):
    user, token = await pending(auth_env)
    raw = token.get_secret_value()
    async with auth_env.database.session_factory() as db, db.begin():
        record = await db.get(OneTimeToken, parse_opaque_token(raw)[0])
        if kind == "expired":
            record.created_at = utc_now() - timedelta(days=2)
            record.expires_at = utc_now() - timedelta(seconds=1)
        elif kind == "consumed":
            record.consumed_at = utc_now()
        elif kind == "disabled":
            await db.execute(
                update(UserAccount)
                .where(UserAccount.id == user.id)
                .values(status=AccountStatus.DISABLED)
            )
    if kind == "invalid":
        raw = str(parse_opaque_token(raw)[0]) + "." + "A" * 43
    if kind == "reissued":
        async with auth_env.database.session_factory() as db:
            await AuthService(db, auth_env.settings).issue_activation(user.id)
    response = await auth_env.client.post(
        PREFIX + "/activate",
        json={"token": raw, "password": "short" if kind == "weak" else PASSWORD},
    )
    assert response.status_code == 400
    async with auth_env.database.session_factory() as db:
        account = await db.get(UserAccount, user.id)
        assert account.password_hash is None and account.activated_at is None
        if kind == "weak":
            assert (await db.get(OneTimeToken, parse_opaque_token(raw)[0])).consumed_at is None


async def test_concurrent_activation_only_once(auth_env):
    _, token = await pending(auth_env)
    body = {"token": token.get_secret_value(), "password": PASSWORD}
    responses = await asyncio.gather(
        auth_env.client.post(PREFIX + "/activate", json=body),
        auth_env.client.post(PREFIX + "/activate", json=body),
    )
    assert sorted(r.status_code for r in responses) == [204, 400]


async def test_account_login_throttle_and_retry_after(auth_env, account_factory):
    await account_factory()
    auth_env.settings.auth_login_account_limit = 2
    for _ in range(2):
        assert (await login(auth_env, password="wrong-password")).status_code == 401
    response = await login(auth_env, "  USER@EXAMPLE.COM  ")
    assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
    assert response.json()["error"]["code"] == "AUTH_RATE_LIMITED"
    keys = [
        key
        async for key in auth_env.redis.scan_iter(
            match=auth_env.settings.auth_rate_limit_prefix + ":*"
        )
    ]
    assert all("user@example.com" not in key and "127.0.0.1" not in key for key in keys)


async def test_ip_throttle_across_account_names(auth_env):
    auth_env.settings.auth_login_ip_limit = 2
    assert (await login(auth_env, "one@example.com")).status_code == 401
    assert (await login(auth_env, "two@example.com")).status_code == 401
    assert (await login(auth_env, "three@example.com")).status_code == 429


async def test_throttle_expires_and_is_atomic(auth_env):
    auth_env.settings.auth_login_account_limit = 2
    auth_env.settings.auth_login_window_seconds = 300
    limiter = LoginThrottle(auth_env.redis, auth_env.settings)
    results = await asyncio.gather(
        *(limiter.check("a@example.com", "127.0.0.1") for _ in range(8)), return_exceptions=True
    )
    assert sum(result is None for result in results) == 2
    assert (
        sum(isinstance(result, AuthError) and result.status_code == 429 for result in results) == 6
    )
    keys = [limiter.key("email", "a@example.com"), limiter.key("ip", "127.0.0.1")]
    for key in keys:
        assert 0 < await auth_env.redis.pttl(key) <= 300_000
        # Move only this fixture's attempt timestamps outside the rolling window.
        members = await auth_env.redis.zrange(key, 0, -1)
        await auth_env.redis.zadd(key, {member: 0 for member in members})
    await limiter.check("a@example.com", "127.0.0.1")
    for key in keys:
        await auth_env.redis.pexpire(key, 1)
    await asyncio.sleep(0.02)
    assert await auth_env.redis.exists(*keys) == 0
    await limiter.check("a@example.com", "127.0.0.1")


async def test_bootstrap_is_one_time_and_race_safe(auth_env):
    async def bootstrap(email):
        async with auth_env.database.session_factory() as db:
            return await AuthService(db, auth_env.settings).bootstrap(email, PASSWORD)

    results = await asyncio.gather(
        bootstrap("first@example.com"), bootstrap("second@example.com"), return_exceptions=True
    )
    assert sum(isinstance(result, AuthError) for result in results) == 1
    async with auth_env.database.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(UserAccount)) == 1
    assert not hasattr(
        next(result for result in results if not isinstance(result, AuthError)), "role"
    )


async def test_bootstrap_rejects_weak_password(auth_env):
    async with auth_env.database.session_factory() as db:
        with pytest.raises(AuthError):
            await AuthService(db, auth_env.settings).bootstrap("first@example.com", "weak")
        assert await db.scalar(select(func.count()).select_from(UserAccount)) == 0


async def test_fk_prevents_silent_history_deletion(auth_env, account_factory):
    user = await account_factory()
    await login(auth_env)
    async with auth_env.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            async with db.begin():
                await db.execute(delete(UserAccount).where(UserAccount.id == user.id))


async def test_migration_downgrade_upgrade_and_indexes(auth_env):
    await auth_env.migrate("base", downgrade=True)
    async with auth_env.database.engine.connect() as connection:
        tables = await connection.run_sync(
            lambda c: inspect(c).get_table_names(schema=auth_env.schema)
        )
        assert set(tables) == {"alembic_version"}
    await auth_env.migrate()
    async with auth_env.database.engine.connect() as connection:
        tables = await connection.run_sync(
            lambda c: inspect(c).get_table_names(schema=auth_env.schema)
        )
        assert set(tables) == {
            "alembic_version",
            "user_accounts",
            "auth_sessions",
            "auth_one_time_tokens",
            "staff_profiles",
            "permissions",
            "roles",
            "role_permissions",
            "global_role_assignments",
            "locations",
            "location_role_assignments",
            "audit_events",
            "reference_sets",
            "reference_values",
            "patients",
            "caregivers",
            "patient_caregivers",
            "programme_components",
            "cmam_episodes",
            "component_enrollments",
            "component_transfers",
            "component_transfer_reasons",
            "sfp_admissions",
            "sfp_follow_up_visits",
            "sfp_intervention_records",
            "sfp_ration_issues",
            "sfp_exit_records",
            "otp_admissions",
            "otp_follow_up_visits",
            "otp_admission_assessments",
            "otp_treatment_records",
            "otp_exit_records",
            "otp_home_visits",
            "otp_home_visit_reasons",
            "otp_home_visit_absence_reasons",
            "otp_exit_follow_up_reports",
            "clinical_rule_sets",
            "clinical_rule_values",
        }
        indexes = await connection.run_sync(
            lambda c: inspect(c).get_indexes("auth_sessions", schema=auth_env.schema)
        )
        assert {row["name"] for row in indexes} == {
            "ix_auth_sessions_expires_at",
            "ix_auth_sessions_user_revoked",
        }


async def test_security_events_do_not_log_secrets(auth_env, account_factory, monkeypatch):
    user = await account_factory()
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if handler.formatter.__class__.__name__ == "JsonFormatter":
            monkeypatch.setattr(handler, "stream", stream)
    response = await login(auth_env)
    raw_cookie = auth_env.client.cookies.get("cmam_refresh")
    access = response.json()["access_token"]
    await auth_env.client.post(PREFIX + "/refresh")
    await auth_env.client.post(PREFIX + "/logout-all", headers=bearer(response))
    await login(auth_env, password="a private wrong password")
    _, token = await pending(auth_env)
    await auth_env.client.post(
        PREFIX + "/activate", json={"token": token.get_secret_value(), "password": PASSWORD}
    )
    output = stream.getvalue()
    for secret in (
        PASSWORD,
        user.password_hash,
        raw_cookie,
        access,
        token.get_secret_value(),
        "a private wrong password",
    ):
        assert secret not in output
    events = {json.loads(line)["message"] for line in output.splitlines()}
    assert {
        "AUTH_LOGIN_SUCCEEDED",
        "AUTH_LOGIN_FAILED",
        "AUTH_SESSION_REFRESHED",
        "AUTH_LOGOUT_ALL",
        "AUTH_ACCOUNT_ACTIVATED",
    } <= events
    request_records = [
        json.loads(line)
        for line in output.splitlines()
        if json.loads(line)["message"].startswith("AUTH_")
    ]
    assert any(UUID(record["request_id"]) for record in request_records if record["request_id"])
