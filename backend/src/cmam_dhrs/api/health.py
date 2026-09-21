import asyncio
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from cmam_dhrs.api.dependencies import SettingsDependency
from cmam_dhrs.core.health import database_available, redis_available

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ok", "degraded", "unavailable"]
    checks: dict[str, Literal["ok", "unavailable"]]


@router.get("/health", response_model=HealthResponse)
async def health(settings: SettingsDependency) -> HealthResponse:
    return HealthResponse(
        service=settings.app_name, version=settings.app_version, environment=settings.app_env
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={
        503: {"model": ReadinessResponse, "description": "Required infrastructure unavailable"}
    },
)
async def readiness(
    request: Request, response: Response, settings: SettingsDependency
) -> ReadinessResponse:
    postgres_ok, redis_ok = await asyncio.gather(
        database_available(
            request.app.state.database.engine, settings.infrastructure_timeout_seconds
        ),
        redis_available(request.app.state.redis, settings.infrastructure_timeout_seconds),
    )
    ready = postgres_ok and (redis_ok or not settings.redis_required)
    response.status_code = 200 if ready else 503
    response.headers["Cache-Control"] = "no-store"
    return ReadinessResponse(
        status=("ok" if redis_ok else "degraded") if ready else "unavailable",
        checks={
            "postgres": "ok" if postgres_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    )
