from sqlalchemy import select, text, update

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.duplicates import find_candidates
from cmam_dhrs.modules.patients.exceptions import patient_error
from cmam_dhrs.modules.patients.models import Caregiver, Patient, PatientCaregiver
from cmam_dhrs.modules.patients.normalization import (
    identity_lock_keys,
    normalize_name,
    normalize_phone,
)
from cmam_dhrs.modules.patients.repository import patient_query, relationships_query
from cmam_dhrs.modules.patients.schemas import (
    CaregiverRelationshipView,
    DuplicateCheck,
    PatientDetail,
    PatientSummary,
)
from cmam_dhrs.modules.patients.search import apply_filters
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.shared.datetime import utc_now

NAME_FIELDS = ("first_name", "middle_name", "last_name")


class PatientService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)

    async def sex_value(self, code):
        if code is None:
            return None
        value = await self.db.scalar(
            select(ReferenceValue)
            .join(ReferenceSet)
            .where(
                ReferenceSet.code == "sex",
                ReferenceSet.is_system.is_(True),
                ReferenceSet.is_active.is_(True),
                ReferenceValue.is_active.is_(True),
                ReferenceValue.code == code,
            )
        )
        if value is None:
            raise patient_error(
                "PATIENT_SEX_INVALID", "Select an active value from the sex reference set.", 400
            )
        return value

    async def registration(self, actor, location_id):
        permissions = await self.access.repo.effective_permissions(actor.user.id, location_id)
        if "patients.create" not in permissions:
            raise patient_error(
                "PATIENT_REGISTRATION_LOCATION_FORBIDDEN",
                "Registration is not permitted at this location.",
                403,
            )
        location = await self.db.get(Location, location_id)
        if location is None:
            raise patient_error("LOCATION_NOT_FOUND", "Location not found.", 404)
        if not location.is_active:
            raise patient_error(
                "PATIENT_REGISTRATION_LOCATION_INACTIVE", "Registration location is inactive."
            )
        return location

    async def patient(self, actor, patient_id, permission, *, lock=False):
        if permission == "patients.read":
            predicate = await visible_patient_predicate(self.access, actor.user.id)
        else:
            predicate = await self.access.scope_filter(
                actor.user.id, permission, Patient.registration_location_id
            )
        query = patient_query().where(Patient.id == patient_id, predicate)
        if lock:
            query = query.with_for_update(of=Patient)
        patient = await self.db.scalar(query.execution_options(populate_existing=True))
        if patient is None:
            raise patient_error("PATIENT_NOT_FOUND", "Patient not found.", 404)
        return patient

    def normalize(self, record):
        for field in NAME_FIELDS:
            setattr(record, field + "_normalized", normalize_name(getattr(record, field)))
        if isinstance(record, Caregiver):
            record.phone_normalized = normalize_phone(record.phone_number)

    async def name_locks(self, *names):
        for key in identity_lock_keys(*names):
            await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def record(
        self, code, actor, patient, *, resource_type="patient", resource_id=None, details=None
    ):
        await self.audit.record_event(
            code,
            actor_user_id=actor.user.id,
            resource_type=resource_type,
            resource_id=resource_id or patient.id,
            location_id=patient.registration_location_id,
            details=details,
        )

    async def detail_view(self, patient):
        # Explicit finite expansion; the nested list endpoint provides full bounded pagination.
        relationships = (await self.db.scalars(relationships_query(patient.id).limit(101))).all()
        return PatientDetail(
            **PatientSummary.model_validate(patient).model_dump(),
            registered_by_user_id=patient.registered_by_user_id,
            updated_at=patient.updated_at,
            caregivers=[
                CaregiverRelationshipView.model_validate(row) for row in relationships[:100]
            ],
            caregivers_has_more=len(relationships) > 100,
        )

    async def detail(self, actor, patient_id):
        async with self.db.begin():
            return await self.detail_view(await self.patient(actor, patient_id, "patients.read"))

    async def listing(self, actor, pagination, filters):
        async with self.db.begin():
            predicate = await visible_patient_predicate(self.access, actor.user.id)
            sex = await self.sex_value(filters.sex_code)
            query = apply_filters(
                patient_query().where(predicate), filters, sex.id if sex else None
            )
            return await self.access.repo.page(query, pagination, PatientSummary)

    async def candidates(self, actor, body, sex):
        predicate = await visible_patient_predicate(self.access, actor.user.id, allow_empty=True)
        return await find_candidates(
            self.db, predicate, body, sex.id if sex else None, body.caregiver
        )

    async def duplicate_check(self, actor, body):
        async with self.access.scoped_mutation(actor):
            await self.registration(actor, body.registration_location_id)
            sex = await self.sex_value(body.sex_code)
            return await self.candidates(actor, body, sex)

    async def create(self, actor, body):
        async with self.access.scoped_mutation(actor):
            location = await self.registration(actor, body.registration_location_id)
            sex = await self.sex_value(body.sex_code)
            await self.name_locks((body.first_name, body.last_name))
            candidate_body = DuplicateCheck(
                **body.model_dump(
                    exclude={
                        "primary_caregiver",
                        "duplicate_review_confirmed",
                        "duplicate_review_note",
                    }
                ),
                caregiver=body.primary_caregiver,
            )
            candidates = await self.candidates(actor, candidate_body, sex)
            if candidates.candidates and not body.duplicate_review_confirmed:
                raise patient_error(
                    "PATIENT_DUPLICATE_REVIEW_REQUIRED",
                    "Review possible existing patient identities before registration.",
                    details=candidates.model_dump(mode="json"),
                )
            patient = Patient(
                **{field: getattr(body, field) for field in NAME_FIELDS},
                sex=sex,
                date_of_birth=body.date_of_birth,
                registration_location=location,
                registered_by_user_id=actor.user.id,
            )
            self.normalize(patient)
            self.db.add(patient)
            await self.db.flush()
            await self.record(EventCode.PATIENT_CREATED, actor, patient)
            if candidates.candidates and body.duplicate_review_confirmed:
                await self.record(
                    EventCode.DUPLICATE_REVIEW_CONFIRMED,
                    actor,
                    patient,
                    details={
                        "candidate_ids": [str(item.patient.id) for item in candidates.candidates],
                        "candidates_truncated": candidates.has_more,
                        "review_confirmed": True,
                        "review_note_provided": body.duplicate_review_note is not None,
                    },
                )
            if body.primary_caregiver is not None:
                await self.new_caregiver(actor, patient, body.primary_caregiver, primary=True)
            return await self.detail_view(patient)

    async def update(self, actor, patient_id, body):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            changes = body.model_dump(exclude_unset=True)
            if "sex_code" in changes:
                sex = await self.sex_value(changes.pop("sex_code"))
                if (sex.id if sex else None) != patient.sex_reference_value_id:
                    changes["sex_reference_value_id"] = sex.id if sex else None
                    patient.sex = sex
            changes = {
                key: value for key, value in changes.items() if getattr(patient, key) != value
            }
            if changes:
                await self.name_locks(
                    (patient.first_name, patient.last_name),
                    (
                        changes.get("first_name", patient.first_name),
                        changes.get("last_name", patient.last_name),
                    ),
                )
                for key, value in changes.items():
                    setattr(patient, key, value)
                self.normalize(patient)
                await self.db.flush()
                await self.record(
                    EventCode.PATIENT_UPDATED,
                    actor,
                    patient,
                    details={"changed_fields": sorted(changes)},
                )
            return await self.detail_view(patient)

    async def relationships(self, actor, patient_id, pagination, include_ended=False):
        async with self.db.begin():
            await self.patient(actor, patient_id, "patients.read")
            return await self.access.repo.page(
                relationships_query(patient_id, include_ended),
                pagination,
                CaregiverRelationshipView,
            )

    async def new_caregiver(self, actor, patient, body, *, primary=False):
        caregiver = Caregiver(**body.model_dump(exclude={"is_primary_contact"}))
        self.normalize(caregiver)
        self.db.add(caregiver)
        await self.db.flush()
        await self.record(
            EventCode.CAREGIVER_CREATED,
            actor,
            patient,
            resource_type="caregiver",
            resource_id=caregiver.id,
        )
        return await self.link(actor, patient, caregiver, primary=primary)

    async def link(self, actor, patient, caregiver, *, primary=False):
        if await self.db.scalar(
            select(PatientCaregiver.id).where(
                PatientCaregiver.patient_id == patient.id,
                PatientCaregiver.caregiver_id == caregiver.id,
                PatientCaregiver.ended_at.is_(None),
            )
        ):
            raise patient_error(
                "CAREGIVER_RELATIONSHIP_EXISTS", "An active relationship already exists."
            )
        link = PatientCaregiver(
            patient_id=patient.id,
            caregiver=caregiver,
            linked_by_user_id=actor.user.id,
            is_primary_contact=False,
        )
        self.db.add(link)
        await self.db.flush()
        await self.record(
            EventCode.CAREGIVER_LINKED,
            actor,
            patient,
            resource_type="patient_caregiver",
            resource_id=link.id,
            details={"caregiver_id": str(caregiver.id)},
        )
        if primary:
            await self.primary(actor, patient, link)
        return CaregiverRelationshipView.model_validate(link)

    async def add_caregiver(self, actor, patient_id, body):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            return await self.new_caregiver(actor, patient, body, primary=body.is_primary_contact)

    async def link_existing(self, actor, patient_id, body):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            # Every caregiver mutation/link/end locks this identity after its patient.
            caregiver = await self.db.scalar(
                select(Caregiver).where(Caregiver.id == body.caregiver_id).with_for_update()
            )
            predicate = await visible_patient_predicate(
                self.access, actor.user.id, allow_empty=True
            )
            globally_readable = "patients.read" in await self.access.repo.effective_permissions(
                actor.user.id
            )
            visible = globally_readable or await self.db.scalar(
                select(PatientCaregiver.id)
                .join(Patient)
                .where(
                    PatientCaregiver.caregiver_id == body.caregiver_id,
                    PatientCaregiver.ended_at.is_(None),
                    predicate,
                )
                .limit(1)
            )
            if caregiver is None or not visible:
                raise patient_error("CAREGIVER_NOT_FOUND", "Caregiver not found.", 404)
            return await self.link(actor, patient, caregiver, primary=body.is_primary_contact)

    async def active_link(self, patient_id, caregiver_id):
        link = await self.db.scalar(
            select(PatientCaregiver).where(
                PatientCaregiver.patient_id == patient_id,
                PatientCaregiver.caregiver_id == caregiver_id,
                PatientCaregiver.ended_at.is_(None),
            )
        )
        if link is None:
            ended = await self.db.scalar(
                select(PatientCaregiver.id)
                .where(
                    PatientCaregiver.patient_id == patient_id,
                    PatientCaregiver.caregiver_id == caregiver_id,
                )
                .limit(1)
            )
            if ended:
                raise patient_error("CAREGIVER_RELATIONSHIP_ENDED", "The relationship has ended.")
            raise patient_error("CAREGIVER_RELATIONSHIP_NOT_FOUND", "Relationship not found.", 404)
        # Target patient is already locked. This also serializes sharing across other patients.
        caregiver = await self.db.scalar(
            select(Caregiver).where(Caregiver.id == caregiver_id).with_for_update()
        )
        link.caregiver = caregiver
        return link

    async def update_caregiver(self, actor, patient_id, caregiver_id, body):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            link = await self.active_link(patient_id, caregiver_id)
            predicate = await self.access.scope_filter(
                actor.user.id, "patients.update", Patient.registration_location_id
            )
            hidden = await self.db.scalar(
                select(PatientCaregiver.id)
                .join(Patient)
                .where(
                    PatientCaregiver.caregiver_id == caregiver_id,
                    PatientCaregiver.ended_at.is_(None),
                    ~predicate,
                )
                .limit(1)
            )
            if hidden:
                raise patient_error(
                    "CAREGIVER_CROSS_SCOPE_UPDATE_DENIED",
                    "Caregiver update requires authority over every active patient relationship.",
                    403,
                )
            caregiver = link.caregiver
            changes = {
                key: value
                for key, value in body.model_dump(exclude_unset=True).items()
                if getattr(caregiver, key) != value
            }
            if changes:
                for key, value in changes.items():
                    setattr(caregiver, key, value)
                self.normalize(caregiver)
                await self.db.flush()
                await self.record(
                    EventCode.CAREGIVER_UPDATED,
                    actor,
                    patient,
                    resource_type="caregiver",
                    resource_id=caregiver.id,
                    details={"changed_fields": sorted(changes)},
                )
            return CaregiverRelationshipView.model_validate(link)

    async def primary(self, actor, patient, link):
        if link.is_primary_contact:
            return
        await self.db.execute(
            update(PatientCaregiver)
            .where(
                PatientCaregiver.patient_id == patient.id,
                PatientCaregiver.ended_at.is_(None),
                PatientCaregiver.is_primary_contact.is_(True),
            )
            .values(is_primary_contact=False)
        )
        link.is_primary_contact = True
        await self.db.flush()
        await self.record(
            EventCode.PRIMARY_CAREGIVER_CHANGED,
            actor,
            patient,
            resource_type="patient_caregiver",
            resource_id=link.id,
            details={"caregiver_id": str(link.caregiver_id)},
        )

    async def make_primary(self, actor, patient_id, caregiver_id):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            link = await self.active_link(patient_id, caregiver_id)
            await self.primary(actor, patient, link)
            return CaregiverRelationshipView.model_validate(link)

    async def end_relationship(self, actor, patient_id, caregiver_id, body):
        async with self.access.scoped_mutation(actor):
            patient = await self.patient(actor, patient_id, "patients.update", lock=True)
            link = await self.active_link(patient_id, caregiver_id)
            link.ended_at = utc_now()
            link.ended_by_user_id = actor.user.id
            link.end_reason = body.reason
            await self.db.flush()
            await self.record(
                EventCode.CAREGIVER_ENDED,
                actor,
                patient,
                resource_type="patient_caregiver",
                resource_id=link.id,
                details={"caregiver_id": str(link.caregiver_id)},
            )
            return CaregiverRelationshipView.model_validate(link)
