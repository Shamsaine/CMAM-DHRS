from fastapi import APIRouter, Depends, Request, Response

from cmam_dhrs.api.dependencies import SettingsDependency
from cmam_dhrs.modules.auth.cookies import clear_refresh_cookie, set_refresh_cookie
from cmam_dhrs.modules.auth.dependencies import AuthServiceDependency, CurrentUser, csrf_guard
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.schemas import (
    AccountView,
    ActivationInput,
    ChangePasswordInput,
    LoginInput,
    TokenResponse,
)
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/auth",
    tags=["authentication"],
    dependencies=[Depends(csrf_guard)],
    responses={status: {"model": ErrorResponse} for status in (400, 401, 403, 409, 429, 503)},
)


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginInput,
    request: Request,
    response: Response,
    service: AuthServiceDependency,
    settings: SettingsDependency,
) -> TokenResponse:
    # Use the ASGI peer; configure trusted proxy forwarding explicitly at deployment.
    ip = request.client.host if request.client else "unknown"
    result = await service.login(body.email, body.password.get_secret_value(), ip)
    set_refresh_cookie(
        response, result.refresh_token.get_secret_value(), result.expires_at, settings
    )
    return result.response


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    service: AuthServiceDependency,
    settings: SettingsDependency,
) -> TokenResponse:
    try:
        result = await service.refresh(request.cookies.get(settings.auth_cookie_name, ""))
    except AuthError as exc:
        if exc.status_code == 401:
            clear_refresh_cookie(response, settings)
            exc.headers["Set-Cookie"] = response.headers["set-cookie"]
        raise
    set_refresh_cookie(
        response, result.refresh_token.get_secret_value(), result.expires_at, settings
    )
    return result.response


@router.get("/me", response_model=AccountView)
async def me(principal: CurrentUser) -> AccountView:
    return principal.user


@router.post("/logout", status_code=204)
async def logout(
    principal: CurrentUser,
    service: AuthServiceDependency,
    settings: SettingsDependency,
    response: Response,
) -> None:
    await service.logout(principal)
    clear_refresh_cookie(response, settings)


@router.post("/logout-all", status_code=204)
async def logout_all(
    principal: CurrentUser,
    service: AuthServiceDependency,
    settings: SettingsDependency,
    response: Response,
) -> None:
    await service.logout(principal, all_sessions=True)
    clear_refresh_cookie(response, settings)


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordInput,
    principal: CurrentUser,
    service: AuthServiceDependency,
    settings: SettingsDependency,
    response: Response,
) -> None:
    await service.change_password(
        principal, body.current_password.get_secret_value(), body.new_password.get_secret_value()
    )
    clear_refresh_cookie(response, settings)


@router.post("/activate", status_code=204)
async def activate(body: ActivationInput, service: AuthServiceDependency) -> None:
    await service.activate(body.token.get_secret_value(), body.password.get_secret_value())
