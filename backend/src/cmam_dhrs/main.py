from fastapi import FastAPI

from cmam_dhrs.api.health import router as health_router
from cmam_dhrs.api.router import create_api_router
from cmam_dhrs.core.config import Settings, get_settings
from cmam_dhrs.core.error_handlers import register_exception_handlers
from cmam_dhrs.core.lifespan import lifespan
from cmam_dhrs.core.logging import configure_logging
from cmam_dhrs.core.middleware import FoundationAPI
from cmam_dhrs.shared.responses import ErrorResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app = FoundationAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="CMAM Digital Health Record System — shared backend foundation",
        # Keep Starlette's traceback responses disabled even during development.
        debug=False,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        responses={status: {"model": ErrorResponse} for status in (404, 422, 500)},
    )
    app.state.settings = settings
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(create_api_router(settings.api_v1_prefix))
    return app
