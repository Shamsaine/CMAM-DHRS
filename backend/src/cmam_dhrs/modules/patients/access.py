from sqlalchemy import false, select, true

from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.patients.models import Patient


async def visible_patient_predicate(access, user_id, *, allow_empty=False):
    """SQL visibility through registration scope or any CMAM service location."""
    if "patients.read" in await access.repo.effective_permissions(user_id):
        return true()

    roots = access.repo.scope_roots(user_id, "patients.read")
    if not await access.db.scalar(roots.limit(1)):
        if allow_empty:
            return false()
        await access.require(user_id, "patients.read")

    visible_locations = access.repo.visible_locations(user_id, "patients.read")
    registration = Patient.registration_location_id.in_(select(visible_locations.c.id))
    enrolled = (
        select(ComponentEnrollment.id)
        .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
        .where(
            CmamEpisode.patient_id == Patient.id,
            ComponentEnrollment.service_location_id.in_(select(visible_locations.c.id)),
        )
        .exists()
    )
    return registration | enrolled
