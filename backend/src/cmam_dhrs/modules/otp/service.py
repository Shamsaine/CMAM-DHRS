from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import (
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ProgrammeComponent,
)
from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.forms import (
    ADMISSION_REFERENCES,
    ENTRY_SUBTYPE_CATEGORY,
    INBOUND_ENTRY_CATEGORY,
    INBOUND_ENTRY_SUBTYPE,
    require_form_version,
)
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpExitRecord
from cmam_dhrs.modules.otp.readmission import (
    check_admission_after_previous_exit,
    check_previous_link,
)
from cmam_dhrs.modules.otp.references import resolve_reference
from cmam_dhrs.modules.otp.schemas import (
    OtpAdmissionCorrection,
    OtpAdmissionCreate,
    OtpAdmissionDetail,
    OtpAdmissionDetailWithExit,
    OtpAdmissionDetailWithExitAndTransfers,
    OtpAdmissionDetailWithTransfers,
    OtpAdmissionFilters,
    OtpAdmissionPage,
    OtpAdmissionSummary,
    OtpEnrollmentView,
    OtpEpisodeView,
    OtpExitSummary,
    OtpTransferOutSummary,
    ReferenceChoice,
)
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.patients.schemas import PatientSummary
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "otp.admissions.read"
CREATE = "otp.admissions.create"
CORRECT = "otp.admissions.correct"
EXITS_READ = "otp.exits.read"
TRANSFERS_READ = "transfers.read"
COMPONENT_CODE = "outpatient_care"
# API field -> (model relationship attribute, reference set per form version).
REFERENCES = ADMISSION_REFERENCES


def _choice(value):
    return ReferenceChoice(code=value.code, label=value.label) if value is not None else None


class OtpAdmissionService:
    """OTP admission orchestration; every write joins the caller's RBAC transaction."""

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.cmam = CmamService(db)

    async def _reference(self, field, code, form_version):
        return await resolve_reference(self.db, field, code, REFERENCES[field][1][form_version])

    @staticmethod
    def _check_entry(category, subtype):
        # Table 4.2 (2010, p.36) states which sub-types are new and which are old cases.
        if category is None or subtype is None:
            return
        if ENTRY_SUBTYPE_CATEGORY.get(subtype.code) != category.code:
            raise otp_error(
                "OTP_ENTRY_CATEGORY_MISMATCH",
                "The admission entry sub-type does not belong to the selected entry category.",
                400,
            )

    async def _check_inbound_entry(self, admission):
        """A transferred-in admission keeps the old-case sub-type of its transfer (Stage 16)."""
        origin = await self.db.scalar(
            select(ProgrammeComponent.code)
            .join(ComponentTransfer, ComponentTransfer.from_component_id == ProgrammeComponent.id)
            .where(ComponentTransfer.id == admission.inbound_transfer_id)
        )
        category = admission.entry_category.code if admission.entry_category else None
        subtype = admission.entry_subtype.code if admission.entry_subtype else None
        if category != INBOUND_ENTRY_CATEGORY or subtype != INBOUND_ENTRY_SUBTYPE[origin]:
            raise otp_error(
                "OTP_INBOUND_ENTRY_MISMATCH",
                "An admission that received a transferred child stays an old case with the "
                "sub-type of its transfer (Table 4.2).",
                400,
            )

    async def _visible_patient(self, user_id, patient_id):
        predicate = await visible_patient_predicate(self.access, user_id)
        patient = await self.db.scalar(
            select(Patient)
            .where(Patient.id == patient_id, predicate)
            .with_for_update(of=Patient)
            .execution_options(populate_existing=True)
        )
        if patient is None:
            raise otp_error("PATIENT_NOT_FOUND", "Patient not found.", 404)
        return patient

    def _record_query(self):
        return (
            select(
                OtpAdmission,
                ComponentEnrollment,
                CmamEpisode,
                Patient,
                ProgrammeComponent,
                Location,
            )
            .join(
                ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id
            )
            .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
            .join(Patient, Patient.id == CmamEpisode.patient_id)
            .join(ProgrammeComponent, ProgrammeComponent.id == ComponentEnrollment.component_id)
            .join(Location, Location.id == ComponentEnrollment.service_location_id)
            .options(
                joinedload(Patient.sex),
                joinedload(Patient.registration_location),
                *(joinedload(getattr(OtpAdmission, attr)) for attr, _ in REFERENCES.values()),
            )
        )

    def record_query(self):
        """Loaded OTP admission query for related admission-scoped OTP workflows."""
        return self._record_query()

    def to_detail(self, row):
        """Serialize an already scoped and loaded admission row for related OTP workflows."""
        return self._detail(row)

    @staticmethod
    def _summary_values(row):
        admission, enrollment, episode, patient, component, location = row
        return {
            "id": admission.id,
            "form_version": admission.form_version,
            "otp_registration_number": admission.otp_registration_number,
            "admission_date": enrollment.enrolled_on,
            "patient": PatientSummary.model_validate(patient),
            "episode": OtpEpisodeView(
                id=episode.id,
                opened_on=episode.opened_on,
                closed_on=episode.closed_on,
                status="closed" if episode.closed_on else "open",
            ),
            "component_enrollment": OtpEnrollmentView(
                id=enrollment.id,
                component_code=component.code,
                component_name=component.name,
                service_location=LocationView.model_validate(location),
                enrolled_on=enrollment.enrolled_on,
                ended_on=enrollment.ended_on,
                status="ended" if enrollment.ended_on else "active",
            ),
            "created_at": admission.created_at,
            "updated_at": admission.updated_at,
        }

    def _summary(self, row):
        return OtpAdmissionSummary(**self._summary_values(row))

    def _detail(self, row):
        admission = row[0]
        return OtpAdmissionDetail(
            **self._summary_values(row),
            age_months=admission.age_months,
            distance_to_home_hours=admission.distance_to_home_hours,
            referral_source=_choice(admission.referral_source),
            bilateral_pitting_oedema=_choice(admission.bilateral_pitting_oedema),
            muac_mm=admission.muac_mm,
            weight_kg=admission.weight_kg,
            height_length_cm=admission.height_length_cm,
            wfh_value=admission.wfh_value,
            wfh_reference_standard=admission.wfh_reference_standard,
            admission_criterion_oedema=admission.admission_criterion_oedema,
            admission_criterion_muac=admission.admission_criterion_muac,
            admission_criterion_wfh=admission.admission_criterion_wfh,
            card_readmission=admission.card_readmission,
            card_relapse=admission.card_relapse,
            card_defaulter=admission.card_defaulter,
            entry_category=_choice(admission.entry_category),
            entry_subtype=_choice(admission.entry_subtype),
            community_health_worker_name=admission.community_health_worker_name,
            previous_otp_admission_id=admission.previous_otp_admission_id,
        )

    async def _transfer_fields(self, admission, enrollment):
        rows = (
            await self.db.execute(
                select(ComponentTransfer, ProgrammeComponent.code)
                .join(
                    ProgrammeComponent, ProgrammeComponent.id == ComponentTransfer.to_component_id
                )
                .where(ComponentTransfer.source_enrollment_id == enrollment.id)
                .order_by(ComponentTransfer.transfer_date, ComponentTransfer.created_at)
            )
        ).all()
        return {
            "inbound_transfer_id": admission.inbound_transfer_id,
            "transfers_out": [
                OtpTransferOutSummary(
                    id=transfer.id,
                    status=transfer.status,
                    transfer_date=transfer.transfer_date,
                    to_component_code=code,
                )
                for transfer, code in rows
            ],
        }

    async def _gated_detail(self, user_id, row):
        """Admission detail plus its exit summary (otp.exits.read at the site) and its transfer
        links (transfers.read at the site, Stage 16)."""
        admission, enrollment, *_, location = row
        permissions = await self.access.repo.effective_permissions(user_id, location.id)
        transfers = (
            await self._transfer_fields(admission, enrollment)
            if TRANSFERS_READ in permissions
            else None
        )
        if EXITS_READ not in permissions:
            if transfers is None:
                return self._detail(row)
            return OtpAdmissionDetailWithTransfers(**self._detail(row).model_dump(), **transfers)
        exit_row = (
            await self.db.execute(
                select(OtpExitRecord, ReferenceValue)
                .join(ReferenceValue, ReferenceValue.id == OtpExitRecord.exit_category_id)
                .where(OtpExitRecord.otp_admission_id == admission.id)
            )
        ).first()
        summary = None
        if exit_row is not None:
            record, category = exit_row
            summary = OtpExitSummary(
                id=record.id,
                exit_category_code=category.code,
                exit_category_label=category.label,
                exit_date=record.exit_date,
            )
        if transfers is None:
            return OtpAdmissionDetailWithExit(**self._detail(row).model_dump(), exit=summary)
        return OtpAdmissionDetailWithExitAndTransfers(
            **self._detail(row).model_dump(), exit=summary, **transfers
        )

    async def _read_predicates(self, user_id):
        patient_predicate = await visible_patient_predicate(self.access, user_id)
        location_predicate = await self.access.scope_filter(
            user_id, READ, ComponentEnrollment.service_location_id
        )
        return patient_predicate, location_predicate

    async def _visible_record(self, user_id, admission_id, *, lock=False):
        patient_predicate, location_predicate = await self._read_predicates(user_id)
        # Refresh from the database so responses show stored NUMERIC scale, not request input.
        query = (
            self._record_query()
            .where(OtpAdmission.id == admission_id, patient_predicate, location_predicate)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(of=OtpAdmission)
        row = (await self.db.execute(query)).first()
        if row is None:
            raise otp_error("OTP_ADMISSION_NOT_FOUND", "OTP admission not found.", 404)
        return row

    async def create(self, actor, body: OtpAdmissionCreate):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, CREATE, body.service_location_id)
            require_form_version(body.form_version)
            patient = await self._visible_patient(actor.user.id, body.patient_id)
            # Stage 16: a child in transit is received through the transfer, not admitted again.
            # The other site is not named.
            open_episode = await self.cmam.get_open_episode(patient.id)
            if open_episode is not None and await self.cmam.has_transfer_in_status(open_episode.id):
                raise otp_error(
                    "OTP_TRANSFER_UNRESOLVED",
                    "This child has an unresolved transfer. Receive the child through the "
                    "transfer, or ask the sending site to redirect or cancel it.",
                )
            return await self.create_admission(actor, body, patient)

    async def create_admission(self, actor, body: OtpAdmissionCreate, patient, *, inbound=None):
        """Shared admission writer for the ordinary path and the transfer-in path (Stage 16).

        The caller owns the transaction, has authorized the location and resolved (and locked)
        the Patient. ``inbound`` is the ComponentTransfer being received, or None.
        """
        if body.admission_date > utc_now().date():
            raise otp_error(
                "OTP_ADMISSION_DATE_INVALID", "Admission date cannot be in the future.", 400
            )
        location = await self.db.scalar(
            select(Location).where(Location.id == body.service_location_id)
        )
        if location is None:
            raise otp_error("OTP_LOCATION_NOT_FOUND", "OTP Site not found.", 404)
        if not location.is_active:
            raise otp_error(
                "OTP_LOCATION_INACTIVE", "New OTP admissions require an active OTP Site."
            )
        component = await self.db.scalar(
            select(ProgrammeComponent).where(ProgrammeComponent.code == COMPONENT_CODE)
        )
        if component is None or not component.is_active:
            raise otp_error(
                "OTP_COMPONENT_UNAVAILABLE", "Outpatient Care is not currently available."
            )
        references = {
            field: await self._reference(field, getattr(body, field), body.form_version)
            for field in REFERENCES
        }
        self._check_entry(references["entry_category_code"], references["entry_subtype_code"])
        # Readmission (Stage 15): never before the Patient's latest OTP exit; a linked earlier
        # admission must satisfy the Table 4.2 definition of the entry sub-type.
        await check_admission_after_previous_exit(self.db, patient.id, body.admission_date)
        subtype = references["entry_subtype_code"]
        await check_previous_link(
            self.db,
            patient_id=patient.id,
            admission_id=None,
            admission_date=body.admission_date,
            previous_id=body.previous_otp_admission_id,
            subtype_code=subtype.code if subtype else None,
            read_predicates=await self._read_predicates(actor.user.id),
        )

        # Shared Stage 7 lifecycle: reuse the open Episode or open one, then start the
        # outpatient_care enrollment. Its rules (one active enrollment per component per
        # Episode, dates, active location) apply unchanged; other components are untouched.
        episode = await self.cmam.get_or_open_episode(
            patient.id, body.admission_date, location.id, actor.user.id
        )
        enrollment = await self.cmam.start_component_enrollment(
            episode.id, COMPONENT_CODE, location.id, body.admission_date, actor.user.id
        )
        values = body.model_dump(
            exclude={"patient_id", "service_location_id", "admission_date", *REFERENCES}
        )
        admission = OtpAdmission(component_enrollment_id=enrollment.id, **values)
        if inbound is not None:
            admission.inbound_transfer_id = inbound.id
        for field, value in references.items():
            setattr(admission, REFERENCES[field][0], value)
        self.db.add(admission)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            constraint = getattr(exc.orig, "constraint_name", None) or getattr(
                getattr(exc.orig, "diag", None), "constraint_name", None
            )
            if constraint != "uq_otp_admissions_component_enrollment_id":
                raise
            raise otp_error(
                "OTP_ADMISSION_EXISTS", "Admission details already exist for this enrollment."
            ) from exc
        await self.audit.record_event(
            EventCode.OTP_ADMISSION_CREATED,
            actor_user_id=actor.user.id,
            resource_type="otp_admission",
            resource_id=admission.id,
            location_id=location.id,
            details={
                "otp_admission_id": str(admission.id),
                "patient_id": str(patient.id),
                "episode_id": str(episode.id),
                "component_enrollment_id": str(enrollment.id),
                "form_version": admission.form_version,
                **({"inbound_transfer_id": str(inbound.id)} if inbound is not None else {}),
            },
        )
        # Already authorized above; reload refreshed so responses show stored NUMERIC scale.
        row = (
            await self.db.execute(
                self._record_query()
                .where(OtpAdmission.id == admission.id)
                .execution_options(populate_existing=True)
            )
        ).first()
        return self._detail(row)

    async def list(self, actor, pagination: PaginationParams, filters: OtpAdmissionFilters):
        async with self.db.begin():
            patient_predicate, location_predicate = await self._read_predicates(actor.user.id)
            conditions = [patient_predicate, location_predicate]
            if filters.patient_id is not None:
                conditions.append(CmamEpisode.patient_id == filters.patient_id)
            if filters.component_enrollment_id is not None:
                conditions.append(
                    OtpAdmission.component_enrollment_id == filters.component_enrollment_id
                )
            if filters.otp_registration_number is not None:
                conditions.append(
                    OtpAdmission.otp_registration_number == filters.otp_registration_number.strip()
                )
            if filters.form_version is not None:
                conditions.append(OtpAdmission.form_version == filters.form_version)
            if filters.service_location_id is not None:
                conditions.append(
                    ComponentEnrollment.service_location_id == filters.service_location_id
                )
            if filters.admission_date_from is not None:
                conditions.append(ComponentEnrollment.enrolled_on >= filters.admission_date_from)
            if filters.admission_date_to is not None:
                conditions.append(ComponentEnrollment.enrolled_on <= filters.admission_date_to)
            total = await self.db.scalar(
                select(func.count(OtpAdmission.id))
                .join(
                    ComponentEnrollment,
                    ComponentEnrollment.id == OtpAdmission.component_enrollment_id,
                )
                .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                .join(Patient, Patient.id == CmamEpisode.patient_id)
                .where(*conditions)
            )
            rows = (
                await self.db.execute(
                    self._record_query()
                    .where(*conditions)
                    .order_by(ComponentEnrollment.enrolled_on.desc(), OtpAdmission.id.desc())
                    .offset(pagination.offset)
                    .limit(pagination.page_size)
                )
            ).all()
            return OtpAdmissionPage(
                items=[self._summary(row) for row in rows],
                total=total,
                **pagination.model_dump(),
            )

    async def detail(self, actor, admission_id):
        async with self.db.begin():
            row = await self._visible_record(actor.user.id, admission_id)
            return await self._gated_detail(actor.user.id, row)

    async def correct(self, actor, admission_id, body: OtpAdmissionCorrection):
        async with self.access.scoped_mutation(actor):
            row = await self._visible_record(actor.user.id, admission_id, lock=True)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            if admission.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_ADMISSION_VERSION_CONFLICT",
                    "The OTP admission changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            changed_fields = []
            for field in REFERENCES:
                if field not in changes:
                    continue
                attribute = REFERENCES[field][0]
                value = await self._reference(field, changes.pop(field), admission.form_version)
                current = getattr(admission, attribute)
                if (current.id if current else None) != (value.id if value else None):
                    setattr(admission, attribute, value)
                    changed_fields.append(field)
            self._check_entry(admission.entry_category, admission.entry_subtype)
            if admission.inbound_transfer_id is not None and {
                "entry_category_code",
                "entry_subtype_code",
            } & set(changed_fields):
                await self._check_inbound_entry(admission)
            if "previous_otp_admission_id" in changes or "entry_subtype_code" in changed_fields:
                await check_previous_link(
                    self.db,
                    patient_id=patient.id,
                    admission_id=admission.id,
                    admission_date=enrollment.enrolled_on,
                    previous_id=changes.get(
                        "previous_otp_admission_id", admission.previous_otp_admission_id
                    ),
                    subtype_code=admission.entry_subtype.code if admission.entry_subtype else None,
                    read_predicates=await self._read_predicates(actor.user.id),
                )
            for field, value in changes.items():
                if getattr(admission, field) != value:
                    setattr(admission, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return await self._gated_detail(actor.user.id, row)
            admission.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_ADMISSION_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_admission",
                resource_id=admission.id,
                location_id=location.id,
                details={
                    "otp_admission_id": str(admission.id),
                    "patient_id": str(patient.id),
                    "episode_id": str(episode.id),
                    "component_enrollment_id": str(enrollment.id),
                    "form_version": admission.form_version,
                    "changed_fields": sorted(changed_fields),
                },
            )
            row = await self._visible_record(actor.user.id, admission.id)
            return await self._gated_detail(actor.user.id, row)
