from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from cmam_dhrs.api.dependencies import DatabaseSession, RedisDependency, SettingsDependency
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.service import AuthService, Principal

bearer = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAccessToken",
    description="Short-lived access JWT from the JSON login endpoint.",
)


def get_auth_service(
    db: DatabaseSession, settings: SettingsDependency, redis: RedisDependency
) -> AuthService:
    return AuthService(db, settings, redis)


AuthServiceDependency = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(
    service: AuthServiceDependency,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None:
        raise AuthError("AUTH_TOKEN_INVALID", "Bearer access token required.")
    return await service.authenticate(credentials.credentials)


CurrentUser = Annotated[Principal, Depends(get_current_user)]


async def csrf_guard(
    request: Request,
    settings: SettingsDependency,
    guard: Annotated[
        str | None, Header(alias="X-CSRF-Guard", description="Send 1 on every auth POST.")
    ] = None,
) -> None:
    """A custom header requires CORS preflight; Origin adds defense against same-site attacks."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin")
    trusted = {*settings.cors_origins, str(request.base_url).rstrip("/")}
    if guard != "1" or (origin is not None and origin not in trusted):
        raise AuthError(
            "AUTH_CSRF_REJECTED", "Request origin or CSRF guard is invalid.", status_code=403
        )
