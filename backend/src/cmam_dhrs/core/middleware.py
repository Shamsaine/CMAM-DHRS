import logging
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import FastAPI
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from cmam_dhrs.core.logging import request_id_context

logger = logging.getLogger("cmam_dhrs.requests")

# Responses under these API prefixes may carry account or patient data: browsers and proxies must
# not store them. Every authenticated router must be mounted under one of them (Stage 19 test).
NO_STORE_PREFIXES = (
    "/auth",
    "/access",
    "/staff",
    "/locations",
    "/audit",
    "/reference-data",
    "/patients",
    "/cmam",
    "/sfp",
    "/otp",
    "/transfers",
    "/clinical-rule-sets",
    "/reports",
)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = Headers(scope=scope).get("X-Request-ID", "")
        try:
            # Bound parsing work; reject nil and non-random identifiers.
            parsed = UUID(incoming) if len(incoming) == 36 else None
            request_id = str(parsed) if parsed and parsed.version == 4 else str(uuid4())
        except ValueError:
            request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_context.set(request_id)
        started = perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                prefix = scope["app"].state.settings.api_v1_prefix
                if any(
                    scope["path"] == prefix + path or scope["path"].startswith(prefix + path + "/")
                    for path in NO_STORE_PREFIXES
                ):
                    headers["Cache-Control"] = "no-store"
                    headers["Pragma"] = "no-cache"
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            route = scope.get("route")
            logger.info(
                "HTTP request completed",
                extra={
                    "method": scope["method"],
                    # Route templates avoid logging patient identifiers and arbitrary URLs.
                    "path": getattr(route, "path", "<unmatched>"),
                    "status_code": status,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                },
            )
            request_id_context.reset(token)


class FoundationAPI(FastAPI):
    """Wrap the complete stack so even server errors and CORS preflights get IDs."""

    def build_middleware_stack(self) -> ASGIApp:
        stack = super().build_middleware_stack()
        settings = self.state.settings
        stack = CORSMiddleware(
            stack,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Authorization", "X-Request-ID", "X-CSRF-Guard"],
            expose_headers=["X-Request-ID"],
        )
        return RequestContextMiddleware(stack)
