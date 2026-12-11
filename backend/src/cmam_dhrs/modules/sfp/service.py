from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient, PatientCaregiver
from cmam_dhrs.modules.patients.schemas import CaregiverRelationshipView, PatientSummary
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.sfp.exceptions import sfp_error
from cmam_dhrs.modules.sfp.models import SfpAdmission
from cmam_dhrs.modules.sfp.schemas import (
    AdmissionEnrollmentView,
    AdmissionEpisodeView,
    SfpAdmissionCorrection,
    SfpAdmissionCreate,
    SfpAdmissionDetail,
    SfpAdmissionFilters,
    SfpAdmissionPage,
    SfpAdmissionSummary,
)
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "sfp.admissions.read"
CREATE = "sfp.admissions.create"
CORRECT = "sfp.admissions.correct"
COMPONENT_CODE = "supplementary_feeding"
ENTRY_SET_CODE = "sfp_entry_category"


class SfpAdmissionService:
    """SFP admission orchestration; all writes join the caller's RBAC transaction."""

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.cmam = CmamService(db)

    async def _entry_category(self, code):
        value = await self.db.scalar(
            select(ReferenceValue)
            .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
            .where(
                ReferenceSet.code == ENTRY_SET_CODE,
                ReferenceSet.is_system.is_(True),
                ReferenceSet.is_active.is_(True),
                ReferenceValue.code == code,
                ReferenceValue.is_active.is_(True),
            )
        )
        if value is None:
            raise sfp_error(
                "SFP_ENTRY_CATEGORY_INVALID",
                "Select an active value from the SFP entry-category reference set.",
                400,
            )
        return value

    async def _visible_patient(self, user_id, patient_id):
        predicate = await visible_patient_predicate(self.access, user_id)
        patient = await self.db.scalar(
            select(Patient)
            .where(Patient.id == patient_id, predicate)
            .with_for_update(of=Patient)
            .execution_options(populate_existing=True)
        )
        if patient is None:
            raise sfp_error(
                "PATIENT_NOT_FOUND",
                "Patient not found.",
                404,
            )
        return patient

    async def _caregiver_relationship(self, patient_id, relationship_id):
        if relationship_id is None:
            return None
        relationship = await self.db.scalar(
            select(PatientCaregiver)
            .where(
                PatientCaregiver.id == relationship_id,
                PatientCaregiver.patient_id == patient_id,
                PatientCaregiver.ended_at.is_(None),
            )
            .with_for_update()
        )
        if relationship is None:
            raise sfp_error(
                "SFP_CAREGIVER_RELATIONSHIP_INVALID",
                "Caregiver must be actively linked to the selected Patient.",
                400,
            )
        return relationship

    def _record_query(self):
        return (
            select(
                SfpAdmission,
                ComponentEnrollment,
                CmamEpisode,
                Patient,
                ProgrammeComponent,
                Location,
            )
            .join(
                ComponentEnrollment,
                ComponentEnrollment.id == SfpAdmission.component_enrollment_id,
            )
            .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
            .join(Patient, Patient.id == CmamEpisode.patient_id)
            .join(ProgrammeComponent, ProgrammeComponent.id == ComponentEnrollment.component_id)
            .join(Location, Location.id == ComponentEnrollment.service_location_id)
            .options(
                joinedload(Patient.sex),
                joinedload(Patient.registration_location),
                joinedload(SfpAdmission.entry_category),
                joinedload(SfpAdmission.caregiver_relationship).joinedload(
                    PatientCaregiver.caregiver
                ),
            )
        )

    def record_query(self):
        """Build the loaded SFP admission query for related admission-scoped workflows."""
        return self._record_query()

    def _summary(self, row, duplicate_warning=False):
        admission, enrollment, episode, patient, component, location = row
        category = admission.entry_category
        caregiver = admission.caregiver_relationship
        return SfpAdmissionSummary(
            id=admission.id,
            sfp_registration_number=admission.sfp_registration_number,
            entry_category_code=category.code,
            entry_category_label=category.label,
            admission_date=enrollment.enrolled_on,
            patient=PatientSummary.model_validate(patient),
            episode=AdmissionEpisodeView(
                id=episode.id,
                opened_on=episode.opened_on,
                closed_on=episode.closed_on,
                status="closed" if episode.closed_on else "open",
            ),
            component_enrollment=AdmissionEnrollmentView(
                id=enrollment.id,
                component_code=component.code,
                component_name=component.name,
                service_location=LocationView.model_validate(location),
                enrolled_on=enrollment.enrolled_on,
                ended_on=enrollment.ended_on,
                status="ended" if enrollment.ended_on else "active",
            ),
            caregiver=(CaregiverRelationshipView.model_validate(caregiver) if caregiver else None),
            created_at=admission.created_at,
            updated_at=admission.updated_at,
            registration_number_duplicate_warning=duplicate_warning,
        )

    def _detail(self, row, duplicate_warning=False):
        return self.to_detail(row, duplicate_warning)

    def to_detail(self, row, duplicate_warning=False):
        """Serialize an already scoped and loaded admission row for related SFP workflows."""
        admission = row[0]
        return SfpAdmissionDetail(
            **self._summary(row, duplicate_warning).model_dump(),
            age_at_admission=admission.age_at_admission,
            weight_kg=admission.weight_kg,
            height_cm=admission.height_cm,
            muac_mm=admission.muac_mm,
            wfh_value=admission.wfh_value,
            wfh_reference_standard=admission.wfh_reference_standard,
            community=admission.community,
            community_leader_name=admission.community_leader_name,
            caregiver_relationship_id=admission.caregiver_relationship_id,
        )

    async def _number_warning(self, user_id, number, *, exclude_id=None):
        if not number:
            return False
        enrollment_scope = await self.access.scope_filter(
            user_id,
            READ,
            ComponentEnrollment.service_location_id,
            allow_empty=True,
        )
        patient_scope = await self.access.scope_filter(
            user_id,
            "patients.read",
            ComponentEnrollment.service_location_id,
            allow_empty=True,
        )
        query = select(SfpAdmission.id).join(
            ComponentEnrollment,
            ComponentEnrollment.id == SfpAdmission.component_enrollment_id,
        )
        conditions = [
            SfpAdmission.sfp_registration_number == number,
            enrollment_scope,
            patient_scope,
        ]
        if exclude_id is not None:
            conditions.append(SfpAdmission.id != exclude_id)
        return bool(await self.db.scalar(select(query.where(*conditions).exists())))

    async def _read_predicates(self, user_id):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, READ, ComponentEnrollment.service_location_id
        )
        return patient_predicate, location_predicate

    async def _visible_record(self, user_id, admission_id, *, lock=False):
        patient_predicate, location_predicate = await self._read_predicates(user_id)
        query = self._record_query().where(
            SfpAdmission.id == admission_id,
            patient_predicate,
            location_predicate,
        )
        if lock:
            query = query.with_for_update(of=SfpAdmission)
        row = (await self.db.execute(query)).first()
        if row is None:
            raise sfp_error("SFP_ADMISSION_NOT_FOUND", "SFP admission not found.", 404)
        return row

    async def create(self, actor, body: SfpAdmissionCreate):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, CREATE, body.service_location_id)
            patient = await self._visible_patient(actor.user.id, body.patient_id)
            if body.admission_date > utc_now().date():
                raise sfp_error(
                    "SFP_ADMISSION_DATE_INVALID", "Admission date cannot be in the future.", 400
                )
            location = await self.db.scalar(
                select(Location).where(Location.id == body.service_location_id)
            )
            if location is None:
                raise sfp_error("SFP_LOCATION_NOT_FOUND", "SFP service location not found.", 404)
            if not location.is_active:
                raise sfp_error(
                    "SFP_LOCATION_INACTIVE",
                    "New SFP admissions require an active service location.",
                )
            component = await self.db.scalar(
                select(ProgrammeComponent).where(ProgrammeComponent.code == COMPONENT_CODE)
            )
            if component is None or not component.is_active:
                raise sfp_error(
                    "SFP_COMPONENT_UNAVAILABLE", "Supplementary Feeding is not currently available."
                )
            category = await self._entry_category(body.entry_category_code)
            caregiver = await self._caregiver_relationship(
                patient.id, body.caregiver_relationship_id
            )
            duplicate_warning = await self._number_warning(
                actor.user.id, body.sfp_registration_number
            )

            episode = await self.cmam.get_or_open_episode(
                patient.id,
                body.admission_date,
                body.service_location_id,
                actor.user.id,
            )
            enrollment = await self.cmam.start_component_enrollment(
                episode.id,
                COMPONENT_CODE,
                body.service_location_id,
                body.admission_date,
                actor.user.id,
            )
            values = body.model_dump(
                exclude={
                    "patient_id",
                    "service_location_id",
                    "admission_date",
                    "entry_category_code",
                }
            )
            admission = SfpAdmission(
                component_enrollment_id=enrollment.id,
                entry_category_id=category.id,
                **values,
            )
            # The FK references a patient-caregiver relationship; the service above
            # verifies that it belongs to this Patient and is currently active.
            if caregiver is not None:
                admission.caregiver_relationship_id = caregiver.id
            self.db.add(admission)
            try:
                await self.db.flush()
            except IntegrityError as exc:
                original = getattr(exc.orig, "constraint_name", None) or getattr(
                    getattr(exc.orig, "diag", None), "constraint_name", None
                )
                if original != "uq_sfp_admissions_component_enrollment_id":
                    raise
                raise sfp_error(
                    "SFP_ADMISSION_EXISTS", "Admission details already exist for this enrollment."
                ) from exc
            await self.audit.record_event(
                EventCode.SFP_ADMISSION_CREATED,
                actor_user_id=actor.user.id,
                resource_type="sfp_admission",
                resource_id=admission.id,
                location_id=body.service_location_id,
                details={
                    "patient_id": str(patient.id),
                    "episode_id": str(episode.id),
                    "component_enrollment_id": str(enrollment.id),
                    "entry_category_code": category.code,
                },
            )
            row = (
                await self.db.execute(self._record_query().where(SfpAdmission.id == admission.id))
            ).first()
            return self._detail(row, duplicate_warning)

    async def list(self, actor, pagination: PaginationParams, filters: SfpAdmissionFilters):
        async with self.db.begin():
            patient_predicate, location_predicate = await self._read_predicates(actor.user.id)
            conditions = [patient_predicate, location_predicate]
            if filters.patient_id is not None:
                conditions.append(CmamEpisode.patient_id == filters.patient_id)
            if filters.component_enrollment_id is not None:
                conditions.append(
                    SfpAdmission.component_enrollment_id == filters.component_enrollment_id
                )
            if filters.sfp_registration_number is not None:
                conditions.append(
                    SfpAdmission.sfp_registration_number == filters.sfp_registration_number.strip()
                )
            if filters.entry_category_code is not None:
                category = await self._entry_category(filters.entry_category_code)
                conditions.append(SfpAdmission.entry_category_id == category.id)
            if filters.service_location_id is not None:
                conditions.append(
                    ComponentEnrollment.service_location_id == filters.service_location_id
                )
            if filters.admission_date_from is not None:
                conditions.append(ComponentEnrollment.enrolled_on >= filters.admission_date_from)
            if filters.admission_date_to is not None:
                conditions.append(ComponentEnrollment.enrolled_on <= filters.admission_date_to)

            count_query = (
                select(func.count(SfpAdmission.id))
                .join(
                    ComponentEnrollment,
                    ComponentEnrollment.id == SfpAdmission.component_enrollment_id,
                )
                .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                .join(Patient, Patient.id == CmamEpisode.patient_id)
                .where(*conditions)
            )
            total = await self.db.scalar(count_query)
            query = (
                self._record_query()
                .where(*conditions)
                .order_by(ComponentEnrollment.enrolled_on.desc(), SfpAdmission.id.desc())
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            rows = (await self.db.execute(query)).all()
            warnings = await self._visible_duplicate_numbers(actor.user.id, rows)
            items = [
                self._summary(
                    row,
                    row[0].sfp_registration_number in warnings
                    if row[0].sfp_registration_number
                    else False,
                )
                for row in rows
            ]
            return SfpAdmissionPage(items=items, total=total, **pagination.model_dump())

    async def _visible_duplicate_numbers(self, user_id, rows):
        numbers = {row[0].sfp_registration_number for row in rows if row[0].sfp_registration_number}
        if not numbers:
            return set()
        enrollment_scope = await self.access.scope_filter(
            user_id,
            READ,
            ComponentEnrollment.service_location_id,
            allow_empty=True,
        )
        patient_scope = await self.access.scope_filter(
            user_id,
            "patients.read",
            ComponentEnrollment.service_location_id,
            allow_empty=True,
        )
        result = await self.db.scalars(
            select(SfpAdmission.sfp_registration_number)
            .join(
                ComponentEnrollment,
                ComponentEnrollment.id == SfpAdmission.component_enrollment_id,
            )
            .where(
                SfpAdmission.sfp_registration_number.in_(numbers),
                enrollment_scope,
                patient_scope,
            )
            .group_by(SfpAdmission.sfp_registration_number)
            .having(func.count(SfpAdmission.id) > 1)
        )
        return set(result)

    async def detail(self, actor, admission_id):
        async with self.db.begin():
            row = await self._visible_record(actor.user.id, admission_id)
            warning = await self._number_warning(
                actor.user.id,
                row[0].sfp_registration_number,
                exclude_id=row[0].id,
            )
            return self._detail(row, warning)

    async def correct(self, actor, admission_id, body: SfpAdmissionCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_record(actor.user.id, admission_id, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            changes = body.model_dump(exclude_unset=True)
            before_category = admission.entry_category.code
            if "entry_category_code" in changes:
                category = await self._entry_category(changes.pop("entry_category_code"))
                if category.id != admission.entry_category_id:
                    admission.entry_category_id = category.id
                    admission.entry_category = category
            if "caregiver_relationship_id" in changes:
                relationship = await self._caregiver_relationship(
                    patient.id, changes["caregiver_relationship_id"]
                )
                changes["caregiver_relationship_id"] = relationship.id if relationship else None
            changed_fields = []
            for field, value in changes.items():
                if getattr(admission, field) != value:
                    setattr(admission, field, value)
                    changed_fields.append(field)
            if (
                "entry_category_code" in body.model_fields_set
                and admission.entry_category.code != before_category
            ):
                changed_fields.append("entry_category_code")
            if not changed_fields:
                warning = await self._number_warning(
                    actor.user.id,
                    admission.sfp_registration_number,
                    exclude_id=admission.id,
                )
                return self._detail(row, warning)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.SFP_ADMISSION_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="sfp_admission",
                resource_id=admission.id,
                location_id=location.id,
                details={
                    "patient_id": str(patient.id),
                    "episode_id": str(episode.id),
                    "component_enrollment_id": str(enrollment.id),
                    "changed_fields": sorted(set(changed_fields)),
                    "entry_category_before": before_category,
                    "entry_category_after": admission.entry_category.code,
                },
            )
            row = await self._visible_record(actor.user.id, admission.id)
            warning = await self._number_warning(
                actor.user.id, admission.sfp_registration_number, exclude_id=admission.id
            )
            return self._detail(row, warning)
