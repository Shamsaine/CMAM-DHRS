from datetime import timedelta
from uuid import uuid4

import jwt
import pytest
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pydantic import SecretStr, ValidationError

from cmam_dhrs.core.config import Settings
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.schemas import ActivationInput, LoginInput, normalize_email
from cmam_dhrs.modules.auth.security import hash_password, validate_password, verify_password
from cmam_dhrs.modules.auth.tokens import (
    REQUIRED_CLAIMS,
    decode_access_token,
    issue_access_token,
    matches_secret,
    new_opaque_token,
    parse_opaque_token,
)
from cmam_dhrs.shared.datetime import utc_now


@pytest.fixture
def jwt_settings(settings):
    settings.secret_key = SecretStr(
        "a-test-signing-key-that-is-long-enough-for-all-hmac-algorithm-tests-123456"
    )
    return settings


@pytest.mark.parametrize(
    "password",
    [
        "gentle river birds gather",
        "  gentle river birds  ",
        "x" * 128,
        "longpasswordwithoutanysymbols",
        "abcdefghijklmn" + chr(0x00E9) + " mountains",
    ],
)
async def test_password_support(password):
    hashed = await hash_password(password)
    assert hashed.startswith("$argon2id$")
    assert hashed != password and password not in hashed
    assert (await verify_password(password, hashed))[0]
    assert not (await verify_password(password + "wrong", hashed))[0]


@pytest.mark.parametrize(
    "password", ["short", "x" * 14, "x" * 129, " " * 20, "line\nbreak password", "passwordpassword"]
)
def test_password_policy_rejects(password):
    with pytest.raises(AuthError) as exc:
        validate_password(password)
    assert exc.value.code == "AUTH_PASSWORD_INVALID"


def test_common_password_hook():
    with pytest.raises(AuthError):
        validate_password("my otherwise valid passphrase", common_check=lambda value: True)


async def test_password_rehash_and_dummy(monkeypatch):
    old = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),)).hash(
        "gentle river birds gather"
    )
    valid, updated = await verify_password("gentle river birds gather", old)
    assert valid and updated and updated != old
    assert (await verify_password("gentle river birds gather", updated))[0]
    from cmam_dhrs.modules.auth import security

    called = []
    original = security.PASSWORD_HASH.verify_and_update

    def capture(password, hashed):
        called.append(hashed)
        return original(password, hashed)

    monkeypatch.setattr(security.PASSWORD_HASH, "verify_and_update", capture)
    assert not (await verify_password("gentle river birds gather", None))[0]
    assert called == [security.DUMMY_HASH]
    assert not (await verify_password("gentle river birds gather", "not-a-valid-hash"))[0]


@pytest.mark.parametrize("email", ["User@Example.COM", "  USER@example.com  ", "user@example.com"])
def test_email_normalization(email):
    assert normalize_email(email) == "user@example.com"
    assert LoginInput(email=email, password="anything").email == "user@example.com"


@pytest.mark.parametrize("email", ["not-email", "a" * 321, "a@example.com\nInjected:header"])
def test_email_invalid(email):
    with pytest.raises((ValueError, ValidationError)):
        normalize_email(email)


def test_secret_input_bounds_and_repr():
    model = LoginInput(email="a@example.com", password="a private password value")
    assert "a private password value" not in repr(model)
    with pytest.raises(ValidationError):
        LoginInput(email="a@example.com", password="x" * 100000)
    with pytest.raises(ValidationError):
        ActivationInput(token="x" * 100000, password="valid password here")


def test_jwt_claims_and_unique_jti(jwt_settings):
    user, session = uuid4(), uuid4()
    first = issue_access_token(user, session, jwt_settings)
    second = issue_access_token(user, session, jwt_settings)
    claims = decode_access_token(first, jwt_settings)
    assert claims.user_id == user and claims.session_id == session
    assert claims.token_id != decode_access_token(second, jwt_settings).token_id
    payload = jwt.decode(first, options={"verify_signature": False})
    assert set(payload) == set(REQUIRED_CLAIMS)
    assert payload["exp"] - payload["iat"] == 900


@pytest.mark.parametrize(
    "mutation",
    [
        "expired",
        "issuer",
        "audience",
        "type",
        "signature",
        "algorithm",
        "malformed",
        "tampered",
        "uuid",
        "future",
        "time_type",
    ],
)
def test_jwt_rejects_invalid(jwt_settings, mutation):
    token = issue_access_token(uuid4(), uuid4(), jwt_settings)
    payload = jwt.decode(token, options={"verify_signature": False})
    key = jwt_settings.secret_key.get_secret_value()
    algorithm = "HS256"
    if mutation == "expired":
        payload["iat"] -= 3600
        payload["nbf"] -= 3600
        payload["exp"] -= 3600
    elif mutation == "issuer":
        payload["iss"] = "wrong"
    elif mutation == "audience":
        payload["aud"] = "wrong"
    elif mutation == "type":
        payload["type"] = "refresh"
    elif mutation == "signature":
        key = "another-wrong-signing-key-of-sufficient-length-1234567890"
    elif mutation == "algorithm":
        algorithm = "HS384"
    elif mutation == "uuid":
        payload["sid"] = "not-a-uuid"
    elif mutation == "future":
        payload["nbf"] = int((utc_now() + timedelta(hours=1)).timestamp())
    elif mutation == "time_type":
        payload["iat"] = str(payload["iat"])
    encoded = jwt.encode(payload, key, algorithm=algorithm)
    if mutation == "malformed":
        encoded = "broken.token"
    if mutation == "tampered":
        other = jwt.encode(payload | {"sub": str(uuid4())}, key, algorithm=algorithm)
        encoded = token.split(".")[0] + "." + other.split(".")[1] + "." + token.split(".")[2]
    with pytest.raises(AuthError):
        decode_access_token(encoded, jwt_settings)


@pytest.mark.parametrize("claim", REQUIRED_CLAIMS)
def test_jwt_required_claims(jwt_settings, claim):
    token = issue_access_token(uuid4(), uuid4(), jwt_settings)
    payload = jwt.decode(token, options={"verify_signature": False})
    del payload[claim]
    with pytest.raises(AuthError):
        decode_access_token(
            jwt.encode(payload, jwt_settings.secret_key.get_secret_value(), algorithm="HS256"),
            jwt_settings,
        )


def test_opaque_tokens():
    identifier = uuid4()
    token, digest = new_opaque_token(identifier)
    raw = token.get_secret_value()
    parsed = parse_opaque_token(raw)
    assert parsed[0] == identifier
    assert len(digest) == 64 and raw not in digest
    assert matches_secret(parsed[1], digest)
    assert not matches_secret("A" * 43, digest)
    assert new_opaque_token(identifier)[0] != token
    for malformed in ("", "not-a-uuid." + "A" * 43, "x" * 100000, raw[:-1], raw.replace(".", "..")):
        assert parse_opaque_token(malformed) is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"jwt_algorithm": "none"},
        {"jwt_access_token_ttl_minutes": 0},
        {"jwt_access_token_ttl_minutes": 61},
        {"refresh_token_ttl_days": 0},
        {"auth_cookie_samesite": "none"},
        {"auth_cookie_name": "bad;name"},
        {"auth_login_account_limit": 0},
    ],
)
def test_auth_settings_validation(settings, overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(settings.model_dump() | overrides))


def test_insecure_production_cookie_rejected(settings):
    config = settings.model_dump() | {
        "app_env": "production",
        "secret_key": "g9mRkL6xy8NaV4E2MqA7jb5XqU0HszZ3",
        "database_url": "postgresql+asyncpg://u:nondefault-db-password@localhost/db",
        "cors_origins": [],
        "auth_cookie_secure": False,
    }
    with pytest.raises(ValidationError, match="AUTH_COOKIE_SECURE"):
        Settings(_env_file=None, **config)
