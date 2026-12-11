from cmam_dhrs.core.exceptions import ApplicationError


def patient_error(code: str, message: str, status: int = 409, details=None):
    return ApplicationError(code, message, status_code=status, details=details)
