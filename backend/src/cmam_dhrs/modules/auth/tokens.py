import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

import jwt
from pydantic import SecretStr

from cmam_dhrs.core.config import Settings
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.shared.datetime import utc_now

REQUIRED_CLAIMS = ["sub", "sid", "jti", "type", "iat", "nbf", "exp", "iss", "aud"]
OPAQUE_PATTERN = re.compile(r"^([0-9a-f-]{36})\.([A-Za-z0-9_-]{43})$")


def secret_digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def new_opaque_token(identifier: UUID) -> tuple[SecretStr, str]:
    secret = secrets.token_urlsafe(32)
    return SecretStr(f"{identifier}.{secret}"), secret_digest(secret)


def parse_opaque_token(token: str) -> tuple[UUID, str] | None:
    if len(token) != 80:
        return None
    match = OPAQUE_PATTERN.fullmatch(token)
    if not match:
        return None
    try:
        identifier = UUID(match[1])
    except ValueError:
        return None
    if str(identifier) != match[1] or identifier.version != 4:
        return None
    return identifier, match[2]


def matches_secret(secret: str, digest: str) -> bool:
    return hmac.compare_digest(secret_digest(secret), digest)


@dataclass(frozen=True)
class AccessClaims:
    user_id: UUID
    session_id: UUID
    token_id: UUID


def issue_access_token(user_id: UUID, session_id: UUID, settings: Settings) -> str:
    now = utc_now()
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "jti": str(uuid4()),
            "type": "access",
            "iat": now,
            "nbf": now,
            "exp": now + timedelta(minutes=settings.jwt_access_token_ttl_minutes),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
        },
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    try:
        if len(token) > 4096:
            raise ValueError("Oversized token")
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": REQUIRED_CLAIMS, "strict_aud": True},
        )
        if payload["type"] != "access":
            raise ValueError("Wrong token type")
        if any(type(payload[key]) is not int for key in ("iat", "nbf", "exp")):
            raise ValueError("Invalid time claims")
        if payload["exp"] <= payload["iat"] or payload["nbf"] != payload["iat"]:
            raise ValueError("Invalid time claims")
        return AccessClaims(UUID(payload["sub"]), UUID(payload["sid"]), UUID(payload["jti"]))
    except jwt.ExpiredSignatureError:
        raise AuthError("AUTH_TOKEN_EXPIRED", "Access token has expired.") from None
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise AuthError("AUTH_TOKEN_INVALID", "Invalid access token.") from None
