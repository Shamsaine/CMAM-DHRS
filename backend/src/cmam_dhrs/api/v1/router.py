from fastapi import APIRouter

from cmam_dhrs.api.health import router as health_router
from cmam_dhrs.modules.access.location_router import router as location_assignment_router
from cmam_dhrs.modules.access.router import router as access_router
from cmam_dhrs.modules.auth.router import router as auth_router
from cmam_dhrs.modules.locations.router import router as location_router
from cmam_dhrs.modules.staff.router import router as staff_router

router = APIRouter()
router.include_router(health_router)
router.include_router(auth_router)
router.include_router(access_router)
router.include_router(staff_router)
# Future feature modules export routers that are included here.

router.include_router(location_router)
router.include_router(location_assignment_router)
