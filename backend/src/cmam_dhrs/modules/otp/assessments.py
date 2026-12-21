from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.otp.assessment_schemas import (
    OtpAssessmentCorrection,
    OtpAssessmentCreate,
    OtpAssessmentView,
    OtpAssessmentViewWithHiv,
)
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.forms import require_supported_child_records
from cmam_dhrs.modules.otp.hiv import HIV_ASSESSMENT_FIELDS, can_read_hiv, hiv_forbidden
from cmam_dhrs.modules.otp.models import ASSESSMENT_REFERENCES, OtpAdmissionAssessment
from cmam_dhrs.modules.otp.references import choice, resolve_reference
from cmam_dhrs.modules.otp.service import OtpAdmissionService
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.shared.datetime import utc_now

READ = "otp.assessments.read"
CREATE = "otp.assessments.create"
CORRECT = "otp.assessments.correct"
PLAIN_FIELDS = (
    "diarrhoea",
    "vomiting",
    "passing_urine",
    "cough",
    "oedema_duration_as_recorded",
    "breastfeeding",
    "reported_problems",
    "respiration_rate_per_min",
    "chest_indrawing",
    "temperature_c",
    "thirsty",
    "disability",
    "measles_given",
    "fully_immunised",
    "on_tb_therapy",
)
HIV_PLAIN_FIELDS = ("hiv_test_date", "on_art", "on_cotrimoxazole_prophylaxis")


class OtpAssessmentService:
    """One admission history and examination record per Nigerian-card OTP admission.

    Recording only: nothing is scored, derived or checked against clinical rules, and no
    lifecycle state changes. HIV fields are gated (see otp/hiv.py).
    """

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.admissions = OtpAdmissionService(db, settings)
        self.visits = OtpFollowUpVisitService(db, settings)

    async def _load(self, admission_id):
        return await self.db.scalar(
            select(OtpAdmissionAssessment)
            .where(OtpAdmissionAssessment.otp_admission_id == admission_id)
            .options(
                *(
                    joinedload(getattr(OtpAdmissionAssessment, attribute))
                    for attribute, _ in ASSESSMENT_REFERENCES.values()
                )
            )
            .execution_options(populate_existing=True)
        )

    def _view(self, row, assessment, hiv_visible):
        values = {field: getattr(assessment, field) for field in PLAIN_FIELDS}
        values.update(
            {
                attribute: choice(getattr(assessment, attribute))
                for field, (attribute, _) in ASSESSMENT_REFERENCES.items()
                if field not in HIV_ASSESSMENT_FIELDS
            }
        )
        common = {
            "id": assessment.id,
            "otp_admission_id": assessment.otp_admission_id,
            "form_version": row[0].form_version,
            "hiv_status_visible": hiv_visible,
            "created_at": assessment.created_at,
            "updated_at": assessment.updated_at,
            "admission": self.admissions.to_detail(row),
            **values,
        }
        if not hiv_visible:
            return OtpAssessmentView(**common)
        return OtpAssessmentViewWithHiv(
            **common,
            **{field: getattr(assessment, field) for field in HIV_PLAIN_FIELDS},
            hiv_test_result=choice(assessment.hiv_test_result),
        )

    async def _hiv_visible(self, user_id, location_id, requested_fields):
        visible = await can_read_hiv(self.access, user_id, location_id)
        if requested_fields & set(HIV_ASSESSMENT_FIELDS) and not visible:
            raise hiv_forbidden()
        return visible

    @staticmethod
    def _details(assessment, admission, patient, enrollment, changed_fields=None):
        # Identifiers only. HIV-gated field names are never listed, so the audit trail cannot
        # disclose that HIV information was recorded or changed.
        details = {
            "otp_admission_assessment_id": str(assessment.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
            "component_enrollment_id": str(enrollment.id),
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(
                field for field in changed_fields if field not in HIV_ASSESSMENT_FIELDS
            )
        return details

    async def create(self, actor, admission_id, body: OtpAssessmentCreate):
        async with self.access.scoped_mutation(actor):
            row = await self.visits.visible_admission(
                actor.user.id, admission_id, CREATE, lock=True
            )
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            require_supported_child_records(admission.form_version)
            hiv_visible = await self._hiv_visible(actor.user.id, location.id, body.model_fields_set)
            if enrollment.ended_on is not None or episode.closed_on is not None:
                raise otp_error(
                    "OTP_ASSESSMENT_ENROLLMENT_ENDED",
                    "A new admission assessment requires an active OTP enrollment.",
                )
            if await self._load(admission.id) is not None:
                raise otp_error(
                    "OTP_ASSESSMENT_EXISTS",
                    "This OTP admission already has an assessment. Correct it instead.",
                )
            references = {
                field: await resolve_reference(self.db, field, getattr(body, field), set_code)
                for field, (_, set_code) in ASSESSMENT_REFERENCES.items()
            }
            assessment = OtpAdmissionAssessment(
                otp_admission_id=admission.id,
                **body.model_dump(exclude=set(ASSESSMENT_REFERENCES)),
            )
            for field, value in references.items():
                setattr(assessment, ASSESSMENT_REFERENCES[field][0], value)
            self.db.add(assessment)
            try:
                await self.db.flush()
            except IntegrityError as error:
                raise otp_error(
                    "OTP_ASSESSMENT_EXISTS",
                    "This OTP admission already has an assessment. Correct it instead.",
                ) from error
            await self.audit.record_event(
                EventCode.OTP_ASSESSMENT_CREATED,
                actor_user_id=actor.user.id,
                resource_type="otp_admission_assessment",
                resource_id=assessment.id,
                location_id=location.id,
                details=self._details(assessment, admission, patient, enrollment),
            )
            return self._view(row, await self._load(admission.id), hiv_visible)

    async def detail(self, actor, admission_id):
        async with self.db.begin():
            row = await self.visits.visible_admission(actor.user.id, admission_id, READ)
            assessment = await self._load(admission_id)
            if assessment is None:
                raise otp_error(
                    "OTP_ASSESSMENT_NOT_FOUND", "OTP admission assessment not found.", 404
                )
            hiv_visible = await can_read_hiv(self.access, actor.user.id, row[5].id)
            return self._view(row, assessment, hiv_visible)

    async def correct(self, actor, admission_id, body: OtpAssessmentCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self.visits.visible_admission(actor.user.id, admission_id, READ, lock=True)
            admission, enrollment, _, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            assessment = await self._load(admission_id)
            if assessment is None:
                raise otp_error(
                    "OTP_ASSESSMENT_NOT_FOUND", "OTP admission assessment not found.", 404
                )
            hiv_visible = await self._hiv_visible(actor.user.id, location.id, body.model_fields_set)
            if assessment.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_ASSESSMENT_VERSION_CONFLICT",
                    "The assessment changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            changed_fields = []
            for field, (attribute, set_code) in ASSESSMENT_REFERENCES.items():
                if field not in changes:
                    continue
                value = await resolve_reference(self.db, field, changes.pop(field), set_code)
                current = getattr(assessment, attribute)
                if (current.id if current else None) != (value.id if value else None):
                    setattr(assessment, attribute, value)
                    changed_fields.append(field)
            for field, value in changes.items():
                if getattr(assessment, field) != value:
                    setattr(assessment, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return self._view(row, assessment, hiv_visible)
            assessment.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_ASSESSMENT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_admission_assessment",
                resource_id=assessment.id,
                location_id=location.id,
                details=self._details(assessment, admission, patient, enrollment, changed_fields),
            )
            return self._view(row, await self._load(admission_id), hiv_visible)
