from cmam_dhrs.core.exceptions import ApplicationError


def cmam_error(code: str, message: str, status: int = 409):
    return ApplicationError(code, message, status_code=status)
