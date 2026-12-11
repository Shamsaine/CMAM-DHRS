from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.cmam.models import ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.models import SfpAdmission, SfpInterventionRecord
from cmam_dhrs.modules.sfp.service import COMPONENT_CODE, SfpAdmissionService


class SfpAdmissionRecordAccess:
    """Shared scope and active-enrollment checks for admission-linked SFP records."""

    def _init_access(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.admissions = SfpAdmissionService(db, settings)

    async def _visible_admission(self, user_id, admission_id, permission, *, lock=False):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, permission, ComponentEnrollment.service_location_id
        )
        query = self.admissions.record_query().where(
            SfpAdmission.id == admission_id,
            ProgrammeComponent.code == COMPONENT_CODE,
            patient_predicate,
            location_predicate,
        )
        if lock:
            query = query.with_for_update(of=[SfpAdmission, ComponentEnrollment])
        row = (await self.db.execute(query)).first()
        if row is None:
            raise sfp_error("SFP_ADMISSION_NOT_FOUND", "SFP admission not found.", 404)
        return row

    async def _visible_record(self, user_id, record_id, permission, model, *, lock=False):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, permission, ComponentEnrollment.service_location_id
        )
        query = (
            self.admissions.record_query()
            .add_columns(model)
            .join(model, model.sfp_admission_id == SfpAdmission.id)
            .where(
                model.id == record_id,
                ProgrammeComponent.code == COMPONENT_CODE,
                patient_predicate,
                location_predicate,
            )
        )
        if model is SfpInterventionRecord:
            query = query.options(joinedload(SfpInterventionRecord.intervention_type))
        if lock:
            query = query.with_for_update(of=model)
        row = (await self.db.execute(query)).first()
        if row is None:
            label = (
                "SFP intervention record"
                if model.__tablename__ == "sfp_intervention_records"
                else "SFP ration issue"
            )
            raise sfp_error("SFP_RECORD_NOT_FOUND", f"{label} not found.", 404)
        return row

    @staticmethod
    def _validate_event_date(event_date, admission_date, label):
        from cmam_dhrs.shared.datetime import utc_now

        if event_date < admission_date:
            raise sfp_error(
                "SFP_EVENT_DATE_INVALID",
                f"{label} date cannot precede the SFP admission date.",
                400,
            )
        if event_date > utc_now().date():
            raise sfp_error(
                "SFP_EVENT_DATE_INVALID",
                f"A recorded {label.lower()} date cannot be in the future.",
                400,
            )

    @staticmethod
    def _require_active(enrollment, episode, label):
        if enrollment.ended_on is not None or episode.closed_on is not None:
            raise sfp_error(
                "SFP_ENROLLMENT_ENDED",
                f"New {label.lower()} records require an active SFP enrollment.",
                409,
            )
