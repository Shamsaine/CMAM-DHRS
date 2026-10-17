import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.shared.responses import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: dict | None = None,
    headers: dict | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            details=details or {},
            request_id=request.state.request_id,
        )
    )
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Pydantic's input, ctx and custom messages may contain sensitive submitted values.
    issues = [{"location": list(error["loc"]), "type": error["type"]} for error in exc.errors()]
    return error_response(
        request, 422, "VALIDATION_ERROR", "Request validation failed", {"issues": issues}
    )


async def application_error(request: Request, exc: ApplicationError) -> JSONResponse:
    return error_response(
        request, exc.status_code, exc.code, exc.message, exc.details, headers=exc.headers
    )


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    try:
        message = HTTPStatus(exc.status_code).phrase
    except ValueError:
        message = "HTTP request failed"
    return error_response(
        request,
        exc.status_code,
        codes.get(exc.status_code, "HTTP_ERROR"),
        message,
        headers=exc.headers,
    )


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled request error", extra={"exception_type": type(exc).__name__})
    return error_response(request, 500, "INTERNAL_SERVER_ERROR", "An unexpected error occurred")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(ApplicationError, application_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, unexpected_error)
