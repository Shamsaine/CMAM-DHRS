from sqlalchemy import func, select

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.models import SfpRationIssue
from cmam_dhrs.modules.sfp.ration_schemas import (
    SfpRationIssueCorrection,
    SfpRationIssueCreate,
    SfpRationIssueDetail,
    SfpRationIssueFilters,
    SfpRationIssuePage,
    SfpRationIssueView,
)
from cmam_dhrs.modules.sfp.record_access import SfpAdmissionRecordAccess
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "sfp.rations.read"
CREATE = "sfp.rations.create"
CORRECT = "sfp.rations.correct"


class SfpRationIssueService(SfpAdmissionRecordAccess):
    """Record beneficiary ration issues without stock or quantity-calculation behavior."""

    def __init__(self, db, settings):
        self._init_access(db, settings)
        self.audit = AuditService(db)

    @staticmethod
    def _view(record):
        return SfpRationIssueView.model_validate(record)

    def _detail(self, admission_row, record):
        return SfpRationIssueDetail(
            **self._view(record).model_dump(),
            admission=self.admissions.to_detail(admission_row),
        )

    async def create(self, actor, admission_id, body: SfpRationIssueCreate):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_admission(actor.user.id, admission_id, CREATE, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            self._require_active(enrollment, episode, "Ration issue")
            self._validate_event_date(
                body.distribution_date, enrollment.enrolled_on, "Ration issue"
            )
            record = SfpRationIssue(
                sfp_admission_id=admission.id,
                **body.model_dump(),
            )
            self.db.add(record)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_RATION_ISSUE_RECORDED,
                actor_user_id=actor.user.id,
                resource_type="sfp_ration_issue",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_ration_issue_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "distribution_date": record.distribution_date.isoformat(),
                },
            )
            return self._detail(row, record)

    async def list_for_admission(
        self, actor, admission_id, pagination: PaginationParams, filters: SfpRationIssueFilters
    ):
        async with self.db.begin():
            admission_row = await self._visible_admission(actor.user.id, admission_id, READ)
            conditions = [SfpRationIssue.sfp_admission_id == admission_id]
            if filters.distribution_date_from:
                conditions.append(
                    SfpRationIssue.distribution_date >= filters.distribution_date_from
                )
            if filters.distribution_date_to:
                conditions.append(SfpRationIssue.distribution_date <= filters.distribution_date_to)
            total = await self.db.scalar(select(func.count(SfpRationIssue.id)).where(*conditions))
            records = await self.db.scalars(
                select(SfpRationIssue)
                .where(*conditions)
                .order_by(
                    SfpRationIssue.distribution_date,
                    SfpRationIssue.created_at,
                    SfpRationIssue.id,
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return SfpRationIssuePage(
                items=[self._view(record) for record in records],
                total=total,
                admission=self.admissions.to_detail(admission_row),
                **pagination.model_dump(),
            )

    async def detail(self, actor, record_id):
        async with self.db.begin():
            row = await self._visible_record(actor.user.id, record_id, READ, SfpRationIssue)
            return self._detail(row[:6], row[6])

    async def correct(self, actor, record_id, body: SfpRationIssueCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_record(
                actor.user.id, record_id, READ, SfpRationIssue, lock=True
            )
            admission, enrollment, episode, patient, _, location, record = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if record.updated_at != body.expected_updated_at:
                raise sfp_error(
                    "SFP_RATION_ISSUE_VERSION_CONFLICT",
                    "The ration issue changed after it was read. Reload before correcting.",
                    409,
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            if "distribution_date" in changes:
                self._validate_event_date(
                    changes["distribution_date"], enrollment.enrolled_on, "Ration issue"
                )
            changed_fields = []
            for field, value in changes.items():
                if getattr(record, field) != value:
                    setattr(record, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return self._detail(row[:6], record)
            record.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_RATION_ISSUE_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="sfp_ration_issue",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_ration_issue_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "distribution_date": record.distribution_date.isoformat(),
                    "changed_fields": sorted(changed_fields),
                },
            )
            return self._detail(row[:6], record)
