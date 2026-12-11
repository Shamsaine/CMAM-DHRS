from fastapi import APIRouter

from cmam_dhrs.api.v1.router import router as v1_router


def create_api_router(prefix: str) -> APIRouter:
    router = APIRouter()
    router.include_router(v1_router, prefix=prefix)
    return router
