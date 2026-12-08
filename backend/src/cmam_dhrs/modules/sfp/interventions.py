from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.intervention_schemas import (
    SfpInterventionCorrection,
    SfpInterventionCreate,
    SfpInterventionDetail,
    SfpInterventionFilters,
    SfpInterventionPage,
    SfpInterventionView,
)
from cmam_dhrs.modules.sfp.models import SfpInterventionRecord
from cmam_dhrs.modules.sfp.record_access import SfpAdmissionRecordAccess
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "sfp.interventions.read"
CREATE = "sfp.interventions.create"
CORRECT = "sfp.interventions.correct"
REFERENCE_SET = "sfp_intervention_type"


class SfpInterventionService(SfpAdmissionRecordAccess):
    """Record source-form interventions as given, without treatment-protocol behavior."""

    def __init__(self, db, settings):
        self._init_access(db, settings)
        self.audit = AuditService(db)

    async def _type(self, code):
        value = await self.db.scalar(
            select(ReferenceValue)
            .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
            .where(
                ReferenceSet.code == REFERENCE_SET,
                ReferenceSet.is_system.is_(True),
                ReferenceSet.is_active.is_(True),
                ReferenceValue.code == code,
                ReferenceValue.is_active.is_(True),
            )
        )
        if value is None:
            raise sfp_error(
                "SFP_INTERVENTION_TYPE_INVALID",
                "Select an active SFP intervention recording category.",
                400,
            )
        return value

    @staticmethod
    def _view(record):
        return SfpInterventionView(
            id=record.id,
            sfp_admission_id=record.sfp_admission_id,
            intervention_type_code=record.intervention_type.code,
            intervention_type_label=record.intervention_type.label,
            occurred_on=record.occurred_on,
            other_description=record.other_description,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def _detail(self, admission_row, record):
        return SfpInterventionDetail(
            **self._view(record).model_dump(),
            admission=self.admissions.to_detail(admission_row),
        )

    async def create(self, actor, admission_id, body: SfpInterventionCreate):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_admission(actor.user.id, admission_id, CREATE, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            self._require_active(enrollment, episode, "Intervention")
            self._validate_event_date(body.occurred_on, enrollment.enrolled_on, "Intervention")
            intervention_type = await self._type(body.intervention_type_code)
            record = SfpInterventionRecord(
                sfp_admission_id=admission.id,
                intervention_type_id=intervention_type.id,
                intervention_type=intervention_type,
                occurred_on=body.occurred_on,
                other_description=body.other_description,
            )
            self.db.add(record)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_INTERVENTION_RECORDED,
                actor_user_id=actor.user.id,
                resource_type="sfp_intervention_record",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_intervention_record_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "occurred_on": record.occurred_on.isoformat(),
                },
            )
            return self._detail(row, record)

    async def list_for_admission(
        self, actor, admission_id, pagination: PaginationParams, filters: SfpInterventionFilters
    ):
        async with self.db.begin():
            admission_row = await self._visible_admission(actor.user.id, admission_id, READ)
            conditions = [SfpInterventionRecord.sfp_admission_id == admission_id]
            if filters.occurred_on_from:
                conditions.append(SfpInterventionRecord.occurred_on >= filters.occurred_on_from)
            if filters.occurred_on_to:
                conditions.append(SfpInterventionRecord.occurred_on <= filters.occurred_on_to)
            total = await self.db.scalar(
                select(func.count(SfpInterventionRecord.id)).where(*conditions)
            )
            records = await self.db.scalars(
                select(SfpInterventionRecord)
                .options(joinedload(SfpInterventionRecord.intervention_type))
                .where(*conditions)
                .order_by(
                    SfpInterventionRecord.occurred_on,
                    SfpInterventionRecord.created_at,
                    SfpInterventionRecord.id,
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return SfpInterventionPage(
                items=[self._view(record) for record in records],
                total=total,
                admission=self.admissions.to_detail(admission_row),
                **pagination.model_dump(),
            )

    async def detail(self, actor, record_id):
        async with self.db.begin():
            row = await self._visible_record(actor.user.id, record_id, READ, SfpInterventionRecord)
            return self._detail(row[:6], row[6])

    async def correct(self, actor, record_id, body: SfpInterventionCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_record(
                actor.user.id, record_id, READ, SfpInterventionRecord, lock=True
            )
            admission, enrollment, episode, patient, _, location, record = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if record.updated_at != body.expected_updated_at:
                raise sfp_error(
                    "SFP_INTERVENTION_VERSION_CONFLICT",
                    "The intervention record changed after it was read. Reload before correcting.",
                    409,
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            intervention_type = None
            if "intervention_type_code" in changes:
                intervention_type = await self._type(changes["intervention_type_code"])
            next_code = (
                intervention_type.code if intervention_type else record.intervention_type.code
            )
            next_description = changes.get("other_description", record.other_description)
            if next_code == "other" and next_description is None:
                raise sfp_error(
                    "SFP_INTERVENTION_DESCRIPTION_REQUIRED",
                    "other_description is required for the other category.",
                    400,
                )
            if next_code != "other":
                if "other_description" in changes and changes["other_description"] is not None:
                    raise sfp_error(
                        "SFP_INTERVENTION_DESCRIPTION_INVALID",
                        "other_description is only valid for the other category.",
                        400,
                    )
                next_description = None
            if "occurred_on" in changes:
                self._validate_event_date(
                    changes["occurred_on"], enrollment.enrolled_on, "Intervention"
                )
            changed_fields = []
            if (
                intervention_type is not None
                and record.intervention_type_id != intervention_type.id
            ):
                record.intervention_type_id = intervention_type.id
                record.intervention_type = intervention_type
                changed_fields.append("intervention_type_code")
            for field in ("occurred_on",):
                if field in changes and getattr(record, field) != changes[field]:
                    setattr(record, field, changes[field])
                    changed_fields.append(field)
            if record.other_description != next_description:
                record.other_description = next_description
                changed_fields.append("other_description")
            if not changed_fields:
                return self._detail(row[:6], record)
            record.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_INTERVENTION_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="sfp_intervention_record",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_intervention_record_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "occurred_on": record.occurred_on.isoformat(),
                    "changed_fields": sorted(changed_fields),
                },
            )
            return self._detail(row[:6], record)
