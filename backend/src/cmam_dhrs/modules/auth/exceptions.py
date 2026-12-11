from cmam_dhrs.core.exceptions import ApplicationError


class AuthError(ApplicationError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 401,
        headers: dict[str, str] | None = None,
    ) -> None:
        response_headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
        if status_code == 401:
            response_headers["WWW-Authenticate"] = "Bearer"
        super().__init__(
            code, message, status_code=status_code, headers=response_headers | (headers or {})
        )


def invalid_credentials() -> AuthError:
    return AuthError("AUTH_INVALID_CREDENTIALS", "Invalid email or password.")


def invalid_activation() -> AuthError:
    return AuthError(
        "AUTH_ACTIVATION_INVALID", "Activation token is invalid or expired.", status_code=400
    )
