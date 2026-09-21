from fastapi import APIRouter

from cmam_dhrs.api.health import router as health_router

router = APIRouter()
router.include_router(health_router)
# Future feature modules export routers that are included here.
