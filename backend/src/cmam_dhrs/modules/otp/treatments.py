from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.forms import require_supported_child_records
from cmam_dhrs.modules.otp.hiv import HIV_MEDICATION_CODES, can_read_hiv, hiv_forbidden
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpFollowUpVisit, OtpTreatmentRecord
from cmam_dhrs.modules.otp.references import choice, resolve_reference
from cmam_dhrs.modules.otp.service import OtpAdmissionService
from cmam_dhrs.modules.otp.treatment_schemas import (
    OtpTreatmentCorrection,
    OtpTreatmentCreate,
    OtpTreatmentDetail,
    OtpTreatmentFilters,
    OtpTreatmentPage,
    OtpTreatmentView,
)
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "otp.treatments.read"
CREATE = "otp.treatments.create"
CORRECT = "otp.treatments.correct"
MEDICATION_SET = "ng_otp_treatment_medication"
TIMING_SET = "ng_otp_treatment_timing"
OTHER = "other"
PLAIN_FIELDS = ("given_on", "dosage_as_recorded", "drug_name", "otp_follow_up_visit_id")


def _medication_ids(codes):
    return (
        select(ReferenceValue.id)
        .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
        .where(ReferenceSet.code == MEDICATION_SET, ReferenceValue.code.in_(codes))
    )


class OtpTreatmentService:
    """Routine medicines, vaccinations and HIV/TB treatment written on the Nigerian OTP card.

    Recording only: no dose is calculated or checked, nothing is scheduled and no lifecycle state
    changes. ART and cotrimoxazole prophylaxis records are gated by otp.hiv_status.read.
    """

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.admissions = OtpAdmissionService(db, settings)
        self.visits = OtpFollowUpVisitService(db, settings)

    async def _load(self, treatment_id):
        return await self.db.scalar(
            select(OtpTreatmentRecord)
            .where(OtpTreatmentRecord.id == treatment_id)
            .options(
                joinedload(OtpTreatmentRecord.medication), joinedload(OtpTreatmentRecord.timing)
            )
            .execution_options(populate_existing=True)
        )

    async def _visible_treatment(self, user_id, treatment_id, permission, *, lock=False):
        query = (
            self.admissions.record_query()
            .join(OtpTreatmentRecord, OtpTreatmentRecord.otp_admission_id == OtpAdmission.id)
            .where(
                OtpTreatmentRecord.id == treatment_id,
                *await self.visits.scope(user_id, permission),
            )
        )
        if lock:
            query = query.with_for_update(of=OtpTreatmentRecord)
        row = (await self.db.execute(query)).first()
        if row is None:
            raise self._not_found()
        treatment = await self._load(treatment_id)
        hiv_visible = await can_read_hiv(self.access, user_id, row[5].id)
        # A hidden HIV-sensitive record answers exactly like a missing one.
        if treatment.medication.code in HIV_MEDICATION_CODES and not hiv_visible:
            raise self._not_found()
        return row, treatment, hiv_visible

    @staticmethod
    def _not_found():
        return otp_error("OTP_TREATMENT_NOT_FOUND", "OTP treatment record not found.", 404)

    @staticmethod
    def _view(treatment, form_version):
        return OtpTreatmentView(
            id=treatment.id,
            otp_admission_id=treatment.otp_admission_id,
            form_version=form_version,
            medication=choice(treatment.medication),
            timing=choice(treatment.timing),
            created_at=treatment.created_at,
            updated_at=treatment.updated_at,
            **{field: getattr(treatment, field) for field in PLAIN_FIELDS},
        )

    def _detail(self, row, treatment):
        return OtpTreatmentDetail(
            **self._view(treatment, row[0].form_version).model_dump(),
            admission=self.admissions.to_detail(row),
        )

    @staticmethod
    def _validate_date(given_on, admission_date):
        if given_on < admission_date:
            raise otp_error(
                "OTP_TREATMENT_DATE_INVALID",
                "A treatment date cannot precede the OTP admission date.",
                400,
            )
        if given_on > utc_now().date():
            raise otp_error(
                "OTP_TREATMENT_DATE_INVALID", "A treatment date cannot be in the future.", 400
            )

    @staticmethod
    def _validate_drug_name(medication, drug_name):
        if medication.code == OTHER and drug_name is None:
            raise otp_error(
                "OTP_TREATMENT_DRUG_NAME_REQUIRED",
                "drug_name is required when the medication is other.",
                400,
            )
        if medication.code != OTHER and drug_name is not None:
            raise otp_error(
                "OTP_TREATMENT_DRUG_NAME_NOT_ALLOWED",
                "drug_name is only recorded when the medication is other.",
                400,
            )

    async def _validate_visit(self, visit_id, admission_id):
        if visit_id is None:
            return
        owner = await self.db.scalar(
            select(OtpFollowUpVisit.otp_admission_id).where(OtpFollowUpVisit.id == visit_id)
        )
        if owner != admission_id:
            raise otp_error(
                "OTP_TREATMENT_VISIT_INVALID",
                "The linked follow-up visit must belong to the same OTP admission.",
                400,
            )

    @staticmethod
    def _details(treatment, admission, patient, enrollment, changed_fields=None):
        # Identifiers only: no medication, dose, drug name or date.
        details = {
            "otp_treatment_record_id": str(treatment.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
            "component_enrollment_id": str(enrollment.id),
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(changed_fields)
        return details

    async def create(self, actor, admission_id, body: OtpTreatmentCreate):
        async with self.access.scoped_mutation(actor):
            row = await self.visits.visible_admission(
                actor.user.id, admission_id, CREATE, lock=True
            )
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            require_supported_child_records(admission.form_version)
            if body.medication_code in HIV_MEDICATION_CODES and not await can_read_hiv(
                self.access, actor.user.id, location.id
            ):
                raise hiv_forbidden()
            if enrollment.ended_on is not None or episode.closed_on is not None:
                raise otp_error(
                    "OTP_TREATMENT_ENROLLMENT_ENDED",
                    "New treatment records require an active OTP enrollment.",
                )
            self._validate_date(body.given_on, enrollment.enrolled_on)
            medication = await resolve_reference(
                self.db, "medication_code", body.medication_code, MEDICATION_SET
            )
            timing = await resolve_reference(self.db, "timing_code", body.timing_code, TIMING_SET)
            self._validate_drug_name(medication, body.drug_name)
            await self._validate_visit(body.otp_follow_up_visit_id, admission.id)
            treatment = OtpTreatmentRecord(
                otp_admission_id=admission.id,
                medication=medication,
                timing=timing,
                **body.model_dump(include=set(PLAIN_FIELDS)),
            )
            self.db.add(treatment)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_TREATMENT_CREATED,
                actor_user_id=actor.user.id,
                resource_type="otp_treatment_record",
                resource_id=treatment.id,
                location_id=location.id,
                details=self._details(treatment, admission, patient, enrollment),
            )
            return self._detail(row, await self._load(treatment.id))

    async def list_for_admission(
        self, actor, admission_id, pagination: PaginationParams, filters: OtpTreatmentFilters
    ):
        async with self.db.begin():
            row = await self.visits.visible_admission(actor.user.id, admission_id, READ)
            hiv_visible = await can_read_hiv(self.access, actor.user.id, row[5].id)
            conditions = [OtpTreatmentRecord.otp_admission_id == admission_id]
            if not hiv_visible:
                conditions.append(
                    OtpTreatmentRecord.medication_id.not_in(_medication_ids(HIV_MEDICATION_CODES))
                )
            if filters.given_on_from is not None:
                conditions.append(OtpTreatmentRecord.given_on >= filters.given_on_from)
            if filters.given_on_to is not None:
                conditions.append(OtpTreatmentRecord.given_on <= filters.given_on_to)
            if filters.medication_code is not None:
                conditions.append(
                    OtpTreatmentRecord.medication_id.in_(_medication_ids([filters.medication_code]))
                )
            total = await self.db.scalar(
                select(func.count(OtpTreatmentRecord.id)).where(*conditions)
            )
            treatments = await self.db.scalars(
                select(OtpTreatmentRecord)
                .where(*conditions)
                .options(
                    joinedload(OtpTreatmentRecord.medication),
                    joinedload(OtpTreatmentRecord.timing),
                )
                .order_by(
                    OtpTreatmentRecord.given_on,
                    OtpTreatmentRecord.created_at,
                    OtpTreatmentRecord.id,
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return OtpTreatmentPage(
                items=[self._view(treatment, row[0].form_version) for treatment in treatments],
                total=total,
                admission=self.admissions.to_detail(row),
                hiv_status_visible=hiv_visible,
                **pagination.model_dump(),
            )

    async def detail(self, actor, treatment_id):
        async with self.db.begin():
            row, treatment, _ = await self._visible_treatment(actor.user.id, treatment_id, READ)
            return self._detail(row, treatment)

    async def correct(self, actor, treatment_id, body: OtpTreatmentCorrection):
        async with self.access.scoped_mutation(actor):
            row, treatment, hiv_visible = await self._visible_treatment(
                actor.user.id, treatment_id, READ, lock=True
            )
            admission, enrollment, _, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            if changes.get("medication_code") in HIV_MEDICATION_CODES and not hiv_visible:
                raise hiv_forbidden()
            if treatment.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_TREATMENT_VERSION_CONFLICT",
                    "The treatment record changed after it was read. Reload it before correcting.",
                )
            # Historical corrections stay available after the enrollment ends.
            if "given_on" in changes:
                self._validate_date(changes["given_on"], enrollment.enrolled_on)
            if "otp_follow_up_visit_id" in changes:
                await self._validate_visit(changes["otp_follow_up_visit_id"], admission.id)
            changed_fields = []
            for field, attribute, set_code in (
                ("medication_code", "medication", MEDICATION_SET),
                ("timing_code", "timing", TIMING_SET),
            ):
                if field not in changes:
                    continue
                value = await resolve_reference(self.db, field, changes.pop(field), set_code)
                current = getattr(treatment, attribute)
                if (current.id if current else None) != (value.id if value else None):
                    setattr(treatment, attribute, value)
                    changed_fields.append(field)
            for field, value in changes.items():
                if getattr(treatment, field) != value:
                    setattr(treatment, field, value)
                    changed_fields.append(field)
            self._validate_drug_name(treatment.medication, treatment.drug_name)
            if not changed_fields:
                return self._detail(row, treatment)
            treatment.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_TREATMENT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_treatment_record",
                resource_id=treatment.id,
                location_id=location.id,
                details=self._details(treatment, admission, patient, enrollment, changed_fields),
            )
            return self._detail(row, await self._load(treatment.id))
