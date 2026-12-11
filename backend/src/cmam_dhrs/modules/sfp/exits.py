from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.exit_schemas import (
    SfpExitCorrection,
    SfpExitCreate,
    SfpExitDetail,
    SfpExitView,
)
from cmam_dhrs.modules.sfp.models import SfpExitRecord
from cmam_dhrs.modules.sfp.record_access import SfpAdmissionRecordAccess
from cmam_dhrs.shared.datetime import utc_now

READ = "sfp.exits.read"
CREATE = "sfp.exits.create"
CORRECT = "sfp.exits.correct"
EXIT_SET_CODE = "sfp_exit_category"


class SfpExitService(SfpAdmissionRecordAccess):
    """Source-form exit recording with atomic shared SFP enrollment closure."""

    def __init__(self, db, settings):
        self._init_access(db, settings)
        self.audit = AuditService(db)
        self.cmam = CmamService(db)

    async def _exit_category(self, code):
        category = await self.db.scalar(
            select(ReferenceValue)
            .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
            .where(
                ReferenceSet.code == EXIT_SET_CODE,
                ReferenceSet.is_system.is_(True),
                ReferenceSet.is_active.is_(True),
                ReferenceValue.code == code,
                ReferenceValue.is_active.is_(True),
            )
        )
        if category is None:
            raise sfp_error(
                "SFP_EXIT_CATEGORY_INVALID",
                "Select an active value from the SFP exit-category reference set.",
                400,
            )
        return category

    async def _visible_exit(self, user_id, exit_id, *, lock=False):
        row = await self._visible_record(user_id, exit_id, READ, SfpExitRecord, lock=lock)
        exit_record = row[6]
        category = await self.db.scalar(
            select(ReferenceValue).where(
                ReferenceValue.id == exit_record.exit_category_reference_id
            )
        )
        exit_record.exit_category = category
        return row

    @staticmethod
    def _view(record):
        return SfpExitView(
            id=record.id,
            sfp_admission_id=record.sfp_admission_id,
            exit_category_code=record.exit_category.code,
            exit_category_label=record.exit_category.label,
            exit_date=record.exit_date,
            discharge_weight_kg=record.discharge_weight_kg,
            discharge_height_cm=record.discharge_height_cm,
            discharge_muac_mm=record.discharge_muac_mm,
            discharge_wfh_value=record.discharge_wfh_value,
            discharge_wfh_reference_standard=record.discharge_wfh_reference_standard,
            length_of_stay_days=record.length_of_stay_days,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def _detail(self, admission_row, record):
        return SfpExitDetail(
            **self._view(record).model_dump(),
            admission=self.admissions.to_detail(admission_row),
        )

    @staticmethod
    def _validate_exit_date(exit_date, admission_date):
        if exit_date < admission_date:
            raise sfp_error(
                "SFP_EXIT_DATE_INVALID", "Exit date cannot precede the SFP admission date.", 400
            )
        if exit_date > utc_now().date():
            raise sfp_error(
                "SFP_EXIT_DATE_INVALID", "A recorded SFP exit date cannot be in the future.", 400
            )

    async def create(self, actor, admission_id, body: SfpExitCreate):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_admission(actor.user.id, admission_id, CREATE, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            if episode.closed_on is not None:
                raise sfp_error(
                    "SFP_EXIT_ENROLLMENT_ENDED",
                    "An SFP exit requires an open CMAM Episode and active SFP enrollment.",
                    409,
                )
            if enrollment.ended_on is not None:
                raise sfp_error(
                    "SFP_EXIT_ENROLLMENT_ALREADY_ENDED",
                    "The linked SFP enrollment is already ended; reconcile it before "
                    "recording an exit.",
                    409,
                )
            existing = await self.db.scalar(
                select(SfpExitRecord.id).where(SfpExitRecord.sfp_admission_id == admission.id)
            )
            if existing is not None:
                raise sfp_error(
                    "SFP_EXIT_ALREADY_EXISTS", "This SFP admission already has an exit."
                )
            self._validate_exit_date(body.exit_date, enrollment.enrolled_on)
            category = await self._exit_category(body.exit_category_code)
            values = body.model_dump(exclude={"exit_category_code"})
            record = SfpExitRecord(
                sfp_admission_id=admission.id,
                exit_category_reference_id=category.id,
                exit_category=category,
                **values,
            )
            self.db.add(record)
            try:
                await self.db.flush()
            except IntegrityError as exc:
                constraint = getattr(exc.orig, "constraint_name", None) or getattr(
                    getattr(exc.orig, "diag", None), "constraint_name", None
                )
                if constraint != "uq_sfp_exit_records_sfp_admission_id":
                    raise
                raise sfp_error(
                    "SFP_EXIT_ALREADY_EXISTS", "This SFP admission already has an exit."
                ) from exc
            await self.cmam.end_component_enrollment(enrollment.id, record.exit_date, actor.user.id)
            await self.audit.record_event(
                EventCode.SFP_EXIT_RECORDED,
                actor_user_id=actor.user.id,
                resource_type="sfp_exit_record",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_exit_record_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "exit_date": record.exit_date.isoformat(),
                },
            )
            return self._detail(row, record)

    async def by_admission(self, actor, admission_id):
        async with self.db.begin():
            row = await self._visible_admission(actor.user.id, admission_id, READ)
            record = await self.db.scalar(
                select(SfpExitRecord)
                .options(joinedload(SfpExitRecord.exit_category))
                .where(SfpExitRecord.sfp_admission_id == admission_id)
            )
            if record is None:
                raise sfp_error("SFP_EXIT_NOT_FOUND", "SFP exit record not found.", 404)
            return self._detail(row, record)

    async def detail(self, actor, exit_id):
        async with self.db.begin():
            row = await self._visible_exit(actor.user.id, exit_id)
            return self._detail(row[:6], row[6])

    async def correct(self, actor, exit_id, body: SfpExitCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_exit(actor.user.id, exit_id, lock=True)
            admission, enrollment, _, patient, _, location, record = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if record.updated_at != body.expected_updated_at:
                raise sfp_error(
                    "SFP_EXIT_VERSION_CONFLICT",
                    "The exit record changed after it was read. Reload it before correcting.",
                    409,
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            if "exit_date" in changes:
                self._validate_exit_date(changes["exit_date"], enrollment.enrolled_on)
            if "exit_category_code" in changes:
                category = await self._exit_category(changes.pop("exit_category_code"))
                changes["exit_category_reference_id"] = category.id
                record.exit_category = category
            changed_fields = []
            for field, value in changes.items():
                if getattr(record, field) != value:
                    setattr(record, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return self._detail(row[:6], record)
            if "exit_date" in changed_fields:
                await self.cmam.correct_component_enrollment_end_date(
                    enrollment.id, record.exit_date, actor.user.id
                )
            record.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_EXIT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="sfp_exit_record",
                resource_id=record.id,
                location_id=location.id,
                details={
                    "sfp_exit_record_id": str(record.id),
                    "sfp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "component_enrollment_id": str(enrollment.id),
                    "exit_date": record.exit_date.isoformat(),
                    "changed_fields": sorted(
                        field.removesuffix("_reference_id") for field in changed_fields
                    ),
                },
            )
            return self._detail(row[:6], record)
