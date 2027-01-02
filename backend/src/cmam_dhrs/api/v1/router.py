from fastapi import APIRouter

from cmam_dhrs.api.health import router as health_router
from cmam_dhrs.modules.access.location_router import router as location_assignment_router
from cmam_dhrs.modules.access.router import router as access_router
from cmam_dhrs.modules.audit.router import router as audit_router
from cmam_dhrs.modules.auth.router import router as auth_router
from cmam_dhrs.modules.clinical_rules.router import router as clinical_rule_router
from cmam_dhrs.modules.cmam.router import patient_episode_router
from cmam_dhrs.modules.cmam.router import router as cmam_router
from cmam_dhrs.modules.locations.router import router as location_router
from cmam_dhrs.modules.otp.exit_router import router as otp_exit_router
from cmam_dhrs.modules.otp.guidance_router import router as otp_guidance_router
from cmam_dhrs.modules.otp.home_visit_router import router as otp_home_visit_router
from cmam_dhrs.modules.otp.record_router import router as otp_record_router
from cmam_dhrs.modules.otp.router import router as otp_admission_router
from cmam_dhrs.modules.otp.visit_router import router as otp_visit_router
from cmam_dhrs.modules.otp.warning_router import router as otp_warning_router
from cmam_dhrs.modules.patients.router import router as patient_router
from cmam_dhrs.modules.reference_data.router import router as reference_router
from cmam_dhrs.modules.reports.router import router as report_router
from cmam_dhrs.modules.sfp.exit_router import router as sfp_exit_router
from cmam_dhrs.modules.sfp.intervention_router import router as sfp_intervention_router
from cmam_dhrs.modules.sfp.ration_router import router as sfp_ration_router
from cmam_dhrs.modules.sfp.router import router as sfp_router
from cmam_dhrs.modules.sfp.visit_router import router as sfp_visit_router
from cmam_dhrs.modules.staff.router import router as staff_router
from cmam_dhrs.modules.transfers.router import otp_router as otp_transfer_router
from cmam_dhrs.modules.transfers.router import router as transfer_router

router = APIRouter()
router.include_router(health_router)
router.include_router(auth_router)
router.include_router(access_router)
router.include_router(staff_router)
# Future feature modules export routers that are included here.

router.include_router(location_router)
router.include_router(location_assignment_router)

router.include_router(audit_router)
router.include_router(reference_router)

router.include_router(patient_router)
router.include_router(patient_episode_router)
router.include_router(cmam_router)
router.include_router(sfp_router)
router.include_router(sfp_visit_router)
router.include_router(sfp_intervention_router)
router.include_router(sfp_ration_router)
router.include_router(sfp_exit_router)
router.include_router(otp_admission_router)
router.include_router(otp_visit_router)
router.include_router(otp_record_router)
router.include_router(otp_exit_router)
router.include_router(otp_guidance_router)
router.include_router(otp_home_visit_router)
router.include_router(otp_warning_router)
router.include_router(otp_transfer_router)
router.include_router(transfer_router)
router.include_router(clinical_rule_router)
router.include_router(report_router)
