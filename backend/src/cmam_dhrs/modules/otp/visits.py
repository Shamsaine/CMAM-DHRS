from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.otp.attendance import facts_for
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.forms import VISIT_REFERENCES
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpFollowUpVisit
from cmam_dhrs.modules.otp.references import choice as _choice
from cmam_dhrs.modules.otp.references import resolve_reference
from cmam_dhrs.modules.otp.service import COMPONENT_CODE, OtpAdmissionService
from cmam_dhrs.modules.otp.visit_schemas import (
    OtpAbsenceCreate,
    OtpAbsenceRecorded,
    OtpAttendance,
    OtpAttendanceFacts,
    OtpVisitCorrection,
    OtpVisitCreate,
    OtpVisitDetail,
    OtpVisitFilters,
    OtpVisitPage,
    OtpVisitView,
)
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "otp.visits.read"
CREATE = "otp.visits.create"
CORRECT = "otp.visits.correct"
# VISIT_REFERENCES (forms.py): API field -> (model relationship, reference set per form version).
PLAIN_FIELDS = (
    "visit_date",
    "visit_number",
    "muac_mm",
    "weight_kg",
    "weight_loss",
    "no_weight_change",
    "height_length_cm",
    "wfh_value",
    "wfh_reference_standard",
    "diarrhoea_days",
    "vomiting_days",
    "fever_days",
    "cough_days",
    "temperature_c",
    "respiratory_rate_per_min",
    "dehydrated",
    "palmar_pallor_anaemia",
    "superficial_infection",
    "action_medication_required",
    "action_medication_details",
    "rutf_sachets_dispensed",
    "examiner_name",
)


class OtpFollowUpVisitService:
    """Admission-scoped OTP follow-up observations in the caller-owned request transaction.

    Recording or correcting a visit never changes any enrollment, Episode, admission or Patient,
    whatever its outcome.
    """

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.admissions = OtpAdmissionService(db, settings)

    async def _reference(self, field, code, form_version):
        """Visits use the value lists of their admission's form version (they inherit it)."""
        return await resolve_reference(
            self.db, field, code, VISIT_REFERENCES[field][1][form_version]
        )

    async def _scope(self, user_id, permission):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, permission, ComponentEnrollment.service_location_id
        )
        return patient_predicate, location_predicate, ProgrammeComponent.code == COMPONENT_CODE

    async def _visible_admission(self, user_id, admission_id, permission, *, lock=False):
        query = self.admissions.record_query().where(
            OtpAdmission.id == admission_id, *await self._scope(user_id, permission)
        )
        if lock:
            query = query.with_for_update(of=[OtpAdmission, ComponentEnrollment])
        row = (await self.db.execute(query)).first()
        if row is None:
            raise otp_error("OTP_ADMISSION_NOT_FOUND", "OTP admission not found.", 404)
        return row

    async def visible_admission(self, user_id, admission_id, permission, *, lock=False):
        """Scoped, loaded admission row for other admission-scoped OTP records (Stage 14)."""
        return await self._visible_admission(user_id, admission_id, permission, lock=lock)

    async def scope(self, user_id, permission):
        """Patient, location and OTP-component predicates for a permission."""
        return await self._scope(user_id, permission)

    async def _load_visit(self, visit_id):
        return await self.db.scalar(
            select(OtpFollowUpVisit)
            .where(OtpFollowUpVisit.id == visit_id)
            .options(
                *(joinedload(getattr(OtpFollowUpVisit, a)) for a, _ in VISIT_REFERENCES.values())
            )
            .execution_options(populate_existing=True)
        )

    async def _visible_visit(self, user_id, visit_id, permission, *, lock=False):
        query = (
            self.admissions.record_query()
            .join(OtpFollowUpVisit, OtpFollowUpVisit.otp_admission_id == OtpAdmission.id)
            .where(OtpFollowUpVisit.id == visit_id, *await self._scope(user_id, permission))
        )
        if lock:
            query = query.with_for_update(of=OtpFollowUpVisit)
        row = (await self.db.execute(query)).first()
        if row is None:
            raise otp_error("OTP_VISIT_NOT_FOUND", "OTP follow-up visit not found.", 404)
        return row, await self._load_visit(visit_id)

    @staticmethod
    def _view(visit, form_version):
        values = {field: getattr(visit, field) for field in PLAIN_FIELDS}
        values.update(
            {
                attribute: _choice(getattr(visit, attribute))
                for attribute, _ in VISIT_REFERENCES.values()
            }
        )
        return OtpVisitView(
            id=visit.id,
            otp_admission_id=visit.otp_admission_id,
            form_version=form_version,
            created_at=visit.created_at,
            updated_at=visit.updated_at,
            **values,
        )

    def _detail(self, admission_row, visit):
        return OtpVisitDetail(
            **self._view(visit, admission_row[0].form_version).model_dump(),
            admission=self.admissions.to_detail(admission_row),
        )

    @staticmethod
    def _validate_date(visit_date, admission_date):
        if visit_date < admission_date:
            raise otp_error(
                "OTP_VISIT_DATE_INVALID", "Visit date cannot precede the OTP admission date.", 400
            )
        if visit_date > utc_now().date():
            raise otp_error(
                "OTP_VISIT_DATE_INVALID", "A follow-up visit date cannot be in the future.", 400
            )

    @staticmethod
    def _details(visit, admission, patient, enrollment, changed_fields=None):
        # Identifiers only: no date, week, measurement, finding, outcome, name or free text.
        details = {
            "otp_follow_up_visit_id": str(visit.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
            "component_enrollment_id": str(enrollment.id),
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(changed_fields)
        return details

    async def create(self, actor, admission_id, body: OtpVisitCreate):
        async with self.access.scoped_mutation(actor):
            row, visit = await self._create(actor, admission_id, body)
            return self._detail(row, visit)

    async def record_absence(self, actor, admission_id, body: OtpAbsenceCreate):
        """Stage 17 (P21): one "absent" column of the OTP card (Annex 6 legend "A= absent").

        Written through the same internal function as an ordinary visit; there is no absence
        table. Nothing is created for a missed session and nothing is compared with any count.
        """
        async with self.access.scoped_mutation(actor):
            visit_body = OtpVisitCreate(
                visit_date=body.absence_date,
                visit_number=body.visit_number,
                visit_outcome_code="absent",
            )
            row, visit = await self._create(actor, admission_id, visit_body, absence=True)
            return OtpAbsenceRecorded(
                visit=self._detail(row, visit),
                attendance=await self._facts(row),
            )

    async def _facts(self, row):
        admission, enrollment, *_ = row
        facts = await facts_for(self.db, admission.id)
        ended = enrollment.ended_on is not None
        return OtpAttendanceFacts(
            last_attended_on=facts["last_attended_on"],
            days_since_last_attended=(
                None if ended else (utc_now().date() - facts["last_attended_on"]).days
            ),
            recorded_consecutive_absences=facts["recorded_consecutive_absences"],
            last_recorded_absence_on=facts["last_recorded_absence_on"],
            enrollment_status="ended" if ended else "active",
        )

    async def attendance(self, actor, admission_id):
        """Plain attendance facts of one OTP admission (computed on read, never compared)."""
        async with self.db.begin():
            row = await self._visible_admission(actor.user.id, admission_id, READ)
            return OtpAttendance(
                otp_admission_id=row[0].id,
                admission_date=row[1].enrolled_on,
                **(await self._facts(row)).model_dump(),
            )

    async def _create(self, actor, admission_id, body: OtpVisitCreate, *, absence=False):
        """The single internal visit writer (ordinary visits and absences)."""
        row = await self._visible_admission(actor.user.id, admission_id, CREATE, lock=True)
        admission, enrollment, episode, patient, _, location = row
        await self.access.require(actor.user.id, CREATE, location.id)
        # Recording safeguard only; no lifecycle rule is added or changed here.
        if enrollment.ended_on is not None or episode.closed_on is not None:
            raise otp_error(
                "OTP_VISIT_ENROLLMENT_ENDED",
                "New follow-up visits require an active OTP (outpatient care) enrollment.",
            )
        self._validate_date(body.visit_date, enrollment.enrolled_on)
        # The admission row lock serialises writers, so the check below is race-free.
        if absence and await self.db.scalar(
            select(OtpFollowUpVisit.id)
            .where(
                OtpFollowUpVisit.otp_admission_id == admission.id,
                OtpFollowUpVisit.visit_date == body.visit_date,
            )
            .limit(1)
        ):
            raise otp_error(
                "OTP_VISIT_DATE_TAKEN",
                "This OTP admission already has a visit on that date; correct it instead.",
            )
        references = {
            field: await self._reference(field, getattr(body, field), admission.form_version)
            for field in VISIT_REFERENCES
        }
        visit = OtpFollowUpVisit(
            otp_admission_id=admission.id,
            **body.model_dump(exclude=set(VISIT_REFERENCES)),
        )
        for field, value in references.items():
            setattr(visit, VISIT_REFERENCES[field][0], value)
        self.db.add(visit)
        await self.db.flush()
        await self.audit.record_event(
            EventCode.OTP_VISIT_CREATED,
            actor_user_id=actor.user.id,
            resource_type="otp_follow_up_visit",
            resource_id=visit.id,
            location_id=location.id,
            details=self._details(visit, admission, patient, enrollment),
        )
        return row, await self._load_visit(visit.id)

    async def list_for_admission(
        self, actor, admission_id, pagination: PaginationParams, filters: OtpVisitFilters
    ):
        async with self.db.begin():
            admission_row = await self._visible_admission(actor.user.id, admission_id, READ)
            conditions = [OtpFollowUpVisit.otp_admission_id == admission_id]
            if filters.visit_date_from is not None:
                conditions.append(OtpFollowUpVisit.visit_date >= filters.visit_date_from)
            if filters.visit_date_to is not None:
                conditions.append(OtpFollowUpVisit.visit_date <= filters.visit_date_to)
            total = await self.db.scalar(select(func.count(OtpFollowUpVisit.id)).where(*conditions))
            visits = await self.db.scalars(
                select(OtpFollowUpVisit)
                .where(*conditions)
                .options(
                    *(
                        joinedload(getattr(OtpFollowUpVisit, a))
                        for a, _ in VISIT_REFERENCES.values()
                    )
                )
                .order_by(
                    OtpFollowUpVisit.visit_date, OtpFollowUpVisit.created_at, OtpFollowUpVisit.id
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return OtpVisitPage(
                items=[self._view(visit, admission_row[0].form_version) for visit in visits],
                total=total,
                admission=self.admissions.to_detail(admission_row),
                **pagination.model_dump(),
            )

    async def detail(self, actor, visit_id):
        async with self.db.begin():
            row, visit = await self._visible_visit(actor.user.id, visit_id, READ)
            return self._detail(row, visit)

    async def correct(self, actor, visit_id, body: OtpVisitCorrection):
        async with self.access.scoped_mutation(actor):
            row, visit = await self._visible_visit(actor.user.id, visit_id, READ, lock=True)
            admission, enrollment, _, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if visit.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_VISIT_VERSION_CONFLICT",
                    "The visit changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            # Historical corrections stay available after the enrollment ends; dates still
            # cannot precede the admission or be in the future.
            if "visit_date" in changes:
                self._validate_date(changes["visit_date"], enrollment.enrolled_on)
            # Corrections keep the admission's form version and its value lists.
            changed_fields = []
            for field in VISIT_REFERENCES:
                if field not in changes:
                    continue
                attribute = VISIT_REFERENCES[field][0]
                value = await self._reference(field, changes.pop(field), admission.form_version)
                current = getattr(visit, attribute)
                if (current.id if current else None) != (value.id if value else None):
                    setattr(visit, attribute, value)
                    changed_fields.append(field)
            for field, value in changes.items():
                if getattr(visit, field) != value:
                    setattr(visit, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return self._detail(row, visit)
            visit.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_VISIT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_follow_up_visit",
                resource_id=visit.id,
                location_id=location.id,
                details=self._details(visit, admission, patient, enrollment, changed_fields),
            )
            return self._detail(row, await self._load_visit(visit.id))
