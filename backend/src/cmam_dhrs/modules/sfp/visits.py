from sqlalchemy import func, select

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.models import SfpAdmission, SfpFollowUpVisit
from cmam_dhrs.modules.sfp.service import COMPONENT_CODE, SfpAdmissionService
from cmam_dhrs.modules.sfp.visit_schemas import (
    SfpFollowUpVisitCorrection,
    SfpFollowUpVisitCreate,
    SfpFollowUpVisitDetail,
    SfpFollowUpVisitFilters,
    SfpFollowUpVisitPage,
    SfpFollowUpVisitView,
)
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "sfp.visits.read"
CREATE = "sfp.visits.create"
CORRECT = "sfp.visits.correct"


class SfpFollowUpVisitService:
    """Admission-scoped SFP observations using the caller-owned request transaction."""

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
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

    async def _visible_visit(self, user_id, visit_id, permission, *, lock=False):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, permission, ComponentEnrollment.service_location_id
        )
        query = (
            self.admissions.record_query()
            .add_columns(SfpFollowUpVisit)
            .join(
                SfpFollowUpVisit,
                SfpFollowUpVisit.sfp_admission_id == SfpAdmission.id,
            )
            .where(
                SfpFollowUpVisit.id == visit_id,
                ProgrammeComponent.code == COMPONENT_CODE,
                patient_predicate,
                location_predicate,
            )
        )
        if lock:
            query = query.with_for_update(of=SfpFollowUpVisit)
        row = (await self.db.execute(query)).first()
        if row is None:
            raise sfp_error("SFP_VISIT_NOT_FOUND", "SFP follow-up visit not found.", 404)
        return row

    def _view(self, visit):
        return SfpFollowUpVisitView.model_validate(visit)

    def _detail(self, admission_row, visit):
        return SfpFollowUpVisitDetail(
            **self._view(visit).model_dump(),
            admission=self.admissions.to_detail(admission_row),
        )

    def _validate_date(self, visit_date, admission_date):
        if visit_date < admission_date:
            raise sfp_error(
                "SFP_VISIT_DATE_INVALID",
                "Visit date cannot precede the SFP admission date.",
                400,
            )
        if visit_date > utc_now().date():
            raise sfp_error(
                "SFP_VISIT_DATE_INVALID",
                "A follow-up visit date cannot be in the future.",
                400,
            )

    async def create(self, actor, admission_id, body: SfpFollowUpVisitCreate):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_admission(actor.user.id, admission_id, CREATE, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            if enrollment.ended_on is not None or episode.closed_on is not None:
                raise sfp_error(
                    "SFP_VISIT_ENROLLMENT_ENDED",
                    "New follow-up visits require an active SFP enrollment.",
                    409,
                )
            self._validate_date(body.visit_date, enrollment.enrolled_on)
            visit = SfpFollowUpVisit(
                sfp_admission_id=admission.id,
                **body.model_dump(),
            )
            self.db.add(visit)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_FOLLOW_UP_VISIT_CREATED,
                actor_user_id=actor.user.id,
                resource_type="sfp_follow_up_visit",
                resource_id=visit.id,
                location_id=location.id,
                details={
                    "sfp_follow_up_visit_id": str(visit.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "visit_date": visit.visit_date.isoformat(),
                },
            )
            return self._detail(row, visit)

    async def list_for_admission(
        self,
        actor,
        admission_id,
        pagination: PaginationParams,
        filters: SfpFollowUpVisitFilters,
    ):
        async with self.db.begin():
            admission_row = await self._visible_admission(actor.user.id, admission_id, READ)
            conditions = [SfpFollowUpVisit.sfp_admission_id == admission_id]
            if filters.visit_date_from is not None:
                conditions.append(SfpFollowUpVisit.visit_date >= filters.visit_date_from)
            if filters.visit_date_to is not None:
                conditions.append(SfpFollowUpVisit.visit_date <= filters.visit_date_to)
            total = await self.db.scalar(select(func.count(SfpFollowUpVisit.id)).where(*conditions))
            visits = await self.db.scalars(
                select(SfpFollowUpVisit)
                .where(*conditions)
                .order_by(
                    SfpFollowUpVisit.visit_date,
                    SfpFollowUpVisit.created_at,
                    SfpFollowUpVisit.id,
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return SfpFollowUpVisitPage(
                items=[self._view(visit) for visit in visits],
                total=total,
                admission=self.admissions.to_detail(admission_row),
                **pagination.model_dump(),
            )

    async def detail(self, actor, visit_id):
        async with self.db.begin():
            row = await self._visible_visit(actor.user.id, visit_id, READ)
            return self._detail(row[:6], row[6])

    async def correct(self, actor, visit_id, body: SfpFollowUpVisitCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_visit(actor.user.id, visit_id, READ, lock=True)
            admission, enrollment, episode, patient, _, location, visit = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if visit.updated_at != body.expected_updated_at:
                raise sfp_error(
                    "SFP_VISIT_VERSION_CONFLICT",
                    "The visit changed after it was read. Reload it before correcting.",
                    409,
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            if "visit_date" in changes:
                self._validate_date(changes["visit_date"], enrollment.enrolled_on)
            changed_fields = []
            for field, value in changes.items():
                before = getattr(visit, field)
                if before != value:
                    setattr(visit, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return self._detail(row[:6], visit)
            visit.updated_at = utc_now()
            await self.db.flush()
            audit_details = {
                "sfp_follow_up_visit_id": str(visit.id),
                "sfp_admission_id": str(admission.id),
                "patient_id": str(patient.id),
                "component_enrollment_id": str(enrollment.id),
                "changed_fields": sorted(changed_fields),
                "visit_date": visit.visit_date.isoformat(),
            }
            await self.audit.record_event(
                EventCode.SFP_FOLLOW_UP_VISIT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="sfp_follow_up_visit",
                resource_id=visit.id,
                location_id=location.id,
                details=audit_details,
            )
            return self._detail(row[:6], visit)
