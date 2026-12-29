"""Transfers between OTP sites and stabilisation care (Stage 16).

Staff make every decision; the system records it and keeps the lifecycle consistent. Nothing here
evaluates Table 4.14, the 4-week or the 7-day value, marks a child missing, or creates a transfer
from a visit outcome (decision register P9-P20). This module never imports clinical_rules.

Lock order in every mutation: CmamService.lock_for_episode_closure (Patient row, then the
exclusive Episode lock), then the transfer row and the OTP rows, re-read under the lock.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, joinedload

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import (
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ComponentTransferReason,
    ProgrammeComponent,
)
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.otp.exits import OtpExitService
from cmam_dhrs.modules.otp.forms import (
    INBOUND_ENTRY_CATEGORY,
    INBOUND_ENTRY_SUBTYPE,
    require_form_version,
)
from cmam_dhrs.modules.otp.hiv import HIV_MEDICATION_CODES
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpFollowUpVisit,
    OtpTreatmentRecord,
)
from cmam_dhrs.modules.otp.references import choice, resolve_reference
from cmam_dhrs.modules.otp.schemas import OtpAdmissionCreate
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.modules.transfers.movements import (
    ALLOWED_MOVEMENTS,
    ARRIVED,
    CANCELLED,
    CORRECT,
    CREATE,
    DESTINATION_VISIBLE,
    DIED_IN_TRANSIT,
    INPATIENT,
    NOT_ARRIVED,
    OTHER_REASON,
    OUTPATIENT,
    PENDING,
    READ,
    RECEIVE,
    RECORD_OUTCOME,
    REFUSED,
    UNRESOLVED,
    VISIT_OUTCOME_HINT,
    not_found,
    require_transition,
    transfer_error,
)
from cmam_dhrs.modules.transfers.schemas import (
    CONDITION_FIELDS,
    TransferAnthropometry,
    TransferChild,
    TransferConditionOnTransfer,
    TransferHint,
    TransferListItem,
    TransferMedicine,
    TransferPage,
    TransferPlace,
    TransferReceived,
    TransferSlip,
)
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

OTP_ADMISSIONS_CREATE = "otp.admissions.create"
OTP_EXITS_CREATE = "otp.exits.create"
OEDEMA_SET = "ng_otp_oedema_grade"
APPETITE_SET = "ng_otp_rutf_test"
ParentTransfer = aliased(ComponentTransfer, name="parent_transfer")
ParentEnrollment = aliased(ComponentEnrollment, name="parent_enrollment")
SourceAdmission = aliased(OtpAdmission, name="source_admission")
OriginLocation = aliased(Location, name="origin_location")
DestinationLocation = aliased(Location, name="destination_location")
FromComponent = aliased(ProgrammeComponent, name="from_component")
ToComponent = aliased(ProgrammeComponent, name="to_component")


def _date_error(message):
    return transfer_error("TRANSFER_DATE_INVALID", message, 400)


class TransferService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.cmam = CmamService(db)
        self.exits = OtpExitService(db, settings)
        self.visits = self.exits.visits
        self.admissions = self.exits.admissions

    # Authorization ------------------------------------------------------------------------------

    async def _held_somewhere(self, user_id, permission):
        repo = self.access.repo
        if permission in await repo.effective_permissions(user_id):
            return True
        return await self.db.scalar(repo.scope_roots(user_id, permission).limit(1)) is not None

    async def _require_somewhere(self, user_id, permission):
        if not await self._held_somewhere(user_id, permission):
            await self.access.require(user_id, permission)

    async def _holds_at(self, user_id, permission, location_ids):
        for location_id in location_ids:
            if location_id is not None and permission in (
                await self.access.repo.effective_permissions(user_id, location_id)
            ):
                return True
        return False

    async def _origin_side(self, transfer):
        """Locations that act for the sending side: the origin and, for a return from the SC,
        the OTP that sent the child there (an SC without users, or not in the system)."""
        locations = [transfer.origin_location_id]
        if transfer.parent_transfer_id is not None:
            locations.append(
                await self.db.scalar(
                    select(ComponentEnrollment.service_location_id)
                    .join(
                        ComponentTransfer,
                        ComponentTransfer.source_enrollment_id == ComponentEnrollment.id,
                    )
                    .where(ComponentTransfer.id == transfer.parent_transfer_id)
                )
            )
        return [location for location in locations if location is not None]

    async def _read_predicates(self, user_id, permission=READ):
        origin = await self.access.scope_filter(
            user_id, permission, ComponentTransfer.origin_location_id, allow_empty=True
        )
        via_parent = await self.access.scope_filter(
            user_id, permission, ParentEnrollment.service_location_id, allow_empty=True
        )
        destination = await self.access.scope_filter(
            user_id, permission, ComponentTransfer.destination_location_id, allow_empty=True
        )
        outgoing = or_(origin, ComponentTransfer.parent_transfer_id.is_not(None) & via_parent)
        incoming = destination & ComponentTransfer.status.in_(DESTINATION_VISIBLE)
        return outgoing, incoming

    def _scoped_query(self, *columns):
        return (
            select(*columns)
            .select_from(ComponentTransfer)
            .outerjoin(ParentTransfer, ParentTransfer.id == ComponentTransfer.parent_transfer_id)
            .outerjoin(ParentEnrollment, ParentEnrollment.id == ParentTransfer.source_enrollment_id)
        )

    async def _find(self, user_id, transfer_id, *checks):
        """Resolve a transfer the caller may act on, without locking.

        ``checks`` are (permission, side) pairs, side being "origin" or "destination"; the
        transfer is found when any pair matches. Not held anywhere: 403. Otherwise hidden: 404.
        """
        permissions = {permission for permission, _ in checks}
        held = [p for p in permissions if await self._held_somewhere(user_id, p)]
        if not held:
            await self.access.require(user_id, sorted(permissions)[0])
        conditions = []
        for permission, side in checks:
            if permission not in held:
                continue
            outgoing, incoming = await self._read_predicates(user_id, permission)
            conditions.append(outgoing if side == "origin" else incoming)
        transfer = await self.db.scalar(
            self._scoped_query(ComponentTransfer).where(
                ComponentTransfer.id == transfer_id, or_(*conditions)
            )
        )
        if transfer is None:
            raise not_found()
        return transfer

    async def _lock(self, transfer):
        """Closure lock order, then the transfer row re-read under the lock."""
        patient_id = await self.db.scalar(
            select(CmamEpisode.patient_id).where(CmamEpisode.id == transfer.episode_id)
        )
        await self.cmam.lock_for_episode_closure(patient_id, transfer.episode_id)
        return await self.db.scalar(
            select(ComponentTransfer)
            .where(ComponentTransfer.id == transfer.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    # Lookups ------------------------------------------------------------------------------------

    async def _component(self, code):
        return await self.db.scalar(
            select(ProgrammeComponent).where(ProgrammeComponent.code == code)
        )

    async def _codes(self, transfer):
        rows = (
            await self.db.execute(
                select(ProgrammeComponent.id, ProgrammeComponent.code).where(
                    ProgrammeComponent.id.in_(
                        [transfer.from_component_id, transfer.to_component_id]
                    )
                )
            )
        ).all()
        codes = dict(rows)
        return codes[transfer.from_component_id], codes[transfer.to_component_id]

    async def _destination_location(self, location_id):
        if location_id is None:
            return None
        location = await self.db.scalar(select(Location).where(Location.id == location_id))
        if location is None or not location.is_active:
            raise transfer_error(
                "TRANSFER_DESTINATION_INVALID",
                "The destination must be an active location, or a facility named as written.",
                400,
            )
        return location

    async def _reasons(self, movement, codes, other_text, *, refusal=False):
        """Reason codes for the movement's set (P17); "other" requires its text."""
        set_code = ALLOWED_MOVEMENTS[movement]
        if set_code is None:
            if codes:
                raise transfer_error(
                    "TRANSFER_REASON_INVALID",
                    "No reason list is printed for a transfer to another OTP: write the reason "
                    "in other_reason_as_recorded.",
                    400,
                )
            if other_text is None:
                raise transfer_error(
                    "TRANSFER_REASON_INVALID",
                    "A transfer to another OTP requires the reason in other_reason_as_recorded.",
                    400,
                )
            return []
        if not codes and not refusal:
            raise transfer_error(
                "TRANSFER_REASON_INVALID", "Select at least one reason for this transfer.", 400
            )
        values = [
            await resolve_reference(self.db, "reason_codes", code, set_code) for code in codes
        ]
        has_other = any(value.code == OTHER_REASON for value in values)
        if has_other != (other_text is not None):
            raise transfer_error(
                "TRANSFER_REASON_INVALID",
                'other_reason_as_recorded is given exactly when the "other" reason is selected.',
                400,
            )
        return values

    async def _condition_refs(self, values):
        refs = {}
        if "oedema_code" in values:
            refs["oedema_id"] = await self._ref_id("oedema_code", values["oedema_code"], OEDEMA_SET)
        if "appetite_test_code" in values:
            refs["appetite_test_id"] = await self._ref_id(
                "appetite_test_code", values["appetite_test_code"], APPETITE_SET
            )
        return refs

    async def _ref_id(self, field, code, set_code):
        value = await resolve_reference(self.db, field, code, set_code)
        return value.id if value is not None else None

    async def _latest_visit(self, admission_id):
        return await self.db.scalar(
            select(func.max(OtpFollowUpVisit.visit_date)).where(
                OtpFollowUpVisit.otp_admission_id == admission_id
            )
        )

    async def _visit_hints(self, visit_id, admission_id, expected_code):
        if visit_id is None:
            return []
        row = (
            await self.db.execute(
                select(OtpFollowUpVisit.otp_admission_id, ReferenceValue.code)
                .outerjoin(ReferenceValue, ReferenceValue.id == OtpFollowUpVisit.visit_outcome_id)
                .where(OtpFollowUpVisit.id == visit_id)
            )
        ).first()
        if row is None or row[0] != admission_id:
            raise transfer_error(
                "TRANSFER_FOLLOW_UP_VISIT_INVALID",
                "follow_up_visit_id must be a follow-up visit of the same OTP admission.",
                400,
            )
        if expected_code is None or row[1] == expected_code:
            return []
        return [
            TransferHint(
                code="VISIT_OUTCOME_DIFFERS",
                message=(
                    "The outcome recorded on the follow-up visit does not match this record. "
                    "It was saved as entered; check both records."
                ),
            )
        ]

    async def _source_admission_row(self, transfer, *, lock=False):
        """The OTP admission the child came from (for a return from SC: through the parent)."""
        enrollment_id = transfer.source_enrollment_id
        if enrollment_id is None and transfer.parent_transfer_id is not None:
            enrollment_id = await self.db.scalar(
                select(ComponentTransfer.source_enrollment_id).where(
                    ComponentTransfer.id == transfer.parent_transfer_id
                )
            )
        query = (
            self.admissions.record_query()
            .where(OtpAdmission.component_enrollment_id == enrollment_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(of=[OtpAdmission, ComponentEnrollment])
        return (await self.db.execute(query)).first()

    # Views --------------------------------------------------------------------------------------

    @staticmethod
    def _place(location_id, location, name):
        if location_id is None and name is None:
            return None
        return TransferPlace(
            location_id=location_id,
            name=location.name if location is not None else name,
            registered=location_id is not None,
        )

    @staticmethod
    def _days_since(transfer):
        if transfer.status not in UNRESOLVED:
            return None
        return (utc_now().date() - transfer.transfer_date).days

    @staticmethod
    def _child(patient, admission):
        return TransferChild(
            first_name=patient.first_name,
            middle_name=patient.middle_name,
            last_name=patient.last_name,
            sex=choice(patient.sex),
            date_of_birth=patient.date_of_birth,
            age_months_at_otp_admission=admission.age_months if admission else None,
        )

    async def _choice_of(self, value_id):
        if value_id is None:
            return None
        return choice(await self.db.get(ReferenceValue, value_id))

    async def slip(self, transfer, *, hints=None):
        transfer = await self.db.scalar(
            select(ComponentTransfer)
            .where(ComponentTransfer.id == transfer.id)
            .execution_options(populate_existing=True)
        )
        from_code, to_code = await self._codes(transfer)
        origin = (
            await self.db.get(Location, transfer.origin_location_id)
            if transfer.origin_location_id
            else None
        )
        destination = (
            await self.db.get(Location, transfer.destination_location_id)
            if transfer.destination_location_id
            else None
        )
        row = await self._source_admission_row(transfer)
        admission, enrollment, _, patient = row[0], row[1], row[2], row[3]
        reasons = await self.db.scalars(
            select(ReferenceValue)
            .join(ComponentTransferReason, ComponentTransferReason.reason_id == ReferenceValue.id)
            .where(ComponentTransferReason.transfer_id == transfer.id)
            .order_by(ReferenceValue.sort_order, ReferenceValue.code)
        )
        # Routine medicines only; HIV-related records are never included and never mentioned.
        medicines = await self.db.scalars(
            select(OtpTreatmentRecord)
            .join(ReferenceValue, ReferenceValue.id == OtpTreatmentRecord.medication_id)
            .options(joinedload(OtpTreatmentRecord.medication))
            .where(
                OtpTreatmentRecord.otp_admission_id == admission.id,
                ReferenceValue.code.not_in(HIV_MEDICATION_CODES),
            )
            .order_by(OtpTreatmentRecord.given_on, OtpTreatmentRecord.id)
        )
        return TransferSlip(
            id=transfer.id,
            status=transfer.status,
            from_component_code=from_code,
            to_component_code=to_code,
            transfer_date=transfer.transfer_date,
            outcome_date=transfer.outcome_date,
            days_since_transfer=self._days_since(transfer),
            origin=self._place(
                transfer.origin_location_id, origin, transfer.origin_name_as_recorded
            ),
            destination=self._place(
                transfer.destination_location_id,
                destination,
                transfer.destination_name_as_recorded,
            ),
            parent_transfer_id=transfer.parent_transfer_id,
            child=self._child(patient, admission),
            otp_registration_number=admission.otp_registration_number,
            otp_admission_date=enrollment.enrolled_on,
            otp_admission_data=TransferAnthropometry(
                weight_kg=admission.weight_kg,
                height_length_cm=admission.height_length_cm,
                muac_mm=admission.muac_mm,
                wfh_value=admission.wfh_value,
                wfh_reference_standard=admission.wfh_reference_standard,
                oedema=choice(admission.bilateral_pitting_oedema),
            ),
            condition_on_transfer=TransferConditionOnTransfer(
                **{field: getattr(transfer, field) for field in CONDITION_FIELDS},
                oedema=await self._choice_of(transfer.oedema_id),
                appetite_test=await self._choice_of(transfer.appetite_test_id),
            ),
            reasons=[choice(value) for value in reasons],
            other_reason_as_recorded=transfer.other_reason_as_recorded,
            treatment_given_as_recorded=transfer.treatment_given_as_recorded,
            comments_as_recorded=transfer.comments_as_recorded,
            transport_as_recorded=transfer.transport_as_recorded,
            receiving_facility_called=transfer.receiving_facility_called,
            refusal_reason_as_recorded=transfer.refusal_reason_as_recorded,
            cancellation_reason_as_recorded=transfer.cancellation_reason_as_recorded,
            routine_medicines=[
                TransferMedicine(
                    medication=choice(record.medication),
                    given_on=record.given_on,
                    dosage_as_recorded=record.dosage_as_recorded,
                )
                for record in medicines
            ],
            hints=hints or [],
            created_at=transfer.created_at,
            updated_at=transfer.updated_at,
        )

    # Audit --------------------------------------------------------------------------------------

    async def _audit(self, code, actor_user_id, transfer, location_id, extra=None):
        # Identifiers only: never the status or outcome (it can reveal death or refusal),
        # reasons, measurements, medicines, facility names as written, free text or HIV data.
        patient_id = await self.db.scalar(
            select(CmamEpisode.patient_id).where(CmamEpisode.id == transfer.episode_id)
        )
        details = {
            "transfer_id": str(transfer.id),
            "patient_id": str(patient_id),
            "episode_id": str(transfer.episode_id),
        }
        for key, value in (
            ("source_enrollment_id", transfer.source_enrollment_id),
            ("parent_transfer_id", transfer.parent_transfer_id),
            ("origin_location_id", transfer.origin_location_id),
            ("destination_location_id", transfer.destination_location_id),
        ):
            if value is not None:
                details[key] = str(value)
        details.update(extra or {})
        await self.audit.record_event(
            code,
            actor_user_id=actor_user_id,
            resource_type="component_transfer",
            resource_id=transfer.id,
            location_id=location_id,
            details=details,
        )

    # Recording from OTP -------------------------------------------------------------------------

    async def _locked_admission(self, user_id, admission_id):
        row = await self.visits.visible_admission(user_id, admission_id, CREATE)
        _, _, episode, patient, _, location = row
        await self.access.require(user_id, CREATE, location.id)
        await self.cmam.lock_for_episode_closure(patient.id, episode.id)
        query = (
            self.admissions.record_query()
            .where(OtpAdmission.id == admission_id)
            .with_for_update(of=[OtpAdmission, ComponentEnrollment])
            .execution_options(populate_existing=True)
        )
        return (await self.db.execute(query)).first()

    def _row_fields(self, body, exclude=()):
        values = body.model_dump(
            exclude={
                "reason_codes",
                "oedema_code",
                "appetite_test_code",
                "to_component_code",
                *exclude,
            }
        )
        return values

    async def _insert(self, transfer, reasons):
        self.db.add(transfer)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            constraint = getattr(exc.orig, "constraint_name", None) or getattr(
                getattr(exc.orig, "diag", None), "constraint_name", None
            )
            if constraint not in {
                "uq_component_transfers_episode_unresolved",
                "uq_component_transfers_source_enrollment_active",
                "uq_component_transfers_parent_onward",
            }:
                raise
            raise transfer_error(
                "TRANSFER_ALREADY_RECORDED",
                "This child already has an unresolved or completed transfer from this enrollment.",
            ) from exc
        for value in reasons:
            self.db.add(ComponentTransferReason(transfer_id=transfer.id, reason_id=value.id))
        await self.db.flush()

    async def record_from_otp(self, actor, admission_id, body, *, refusal=False):
        """Record a transfer from OTP (P9) or a refusal of transfer (2010 p.46)."""
        async with self.access.scoped_mutation(actor):
            user_id = actor.user.id
            row = await self._locked_admission(user_id, admission_id)
            admission, enrollment, episode, _, _, location = row
            if enrollment.ended_on is not None or episode.closed_on is not None:
                raise transfer_error(
                    "TRANSFER_ENROLLMENT_ENDED",
                    "A transfer requires an open CMAM Episode and an active OTP enrollment.",
                )
            target_code = INPATIENT if refusal else body.to_component_code
            movement = (OUTPATIENT, target_code)
            today = utc_now().date()
            if body.transfer_date < enrollment.enrolled_on:
                raise _date_error("The transfer date cannot precede the OTP admission date.")
            if body.transfer_date > today:
                raise _date_error("The transfer date cannot be in the future.")
            if not refusal:
                latest = await self._latest_visit(admission.id)
                if latest is not None and body.transfer_date < latest:
                    raise _date_error(
                        "The transfer date cannot precede the latest recorded follow-up visit."
                    )
            reasons = await self._reasons(
                movement, body.reason_codes, body.other_reason_as_recorded, refusal=refusal
            )
            destination = await self._destination_location(body.destination_location_id)
            if (
                target_code == OUTPATIENT
                and destination is not None
                and (destination.id == location.id)
            ):
                raise transfer_error(
                    "TRANSFER_DESTINATION_INVALID",
                    "A transfer to another OTP must go to a different location.",
                    400,
                )
            hints = await self._visit_hints(
                body.follow_up_visit_id,
                admission.id,
                VISIT_OUTCOME_HINT.get(REFUSED if refusal else target_code),
            )
            source = await self._component(OUTPATIENT)
            target = await self._component(target_code)
            transfer = ComponentTransfer(
                episode_id=episode.id,
                from_component_id=source.id,
                to_component_id=target.id,
                source_enrollment_id=enrollment.id,
                origin_location_id=location.id,
                status=REFUSED if refusal else PENDING,
                recorded_by_user_id=user_id,
                **self._row_fields(body),
                **await self._condition_refs(body.model_dump()),
            )
            await self._insert(transfer, reasons)
            if not refusal:
                # Table 7.2 / Fig 7.1: the child has exited the site, not the programme.
                await self.cmam.end_component_enrollment(enrollment.id, body.transfer_date, user_id)
            await self._audit(
                EventCode.CMAM_TRANSFER_RECORDED,
                user_id,
                transfer,
                location.id,
                {
                    "component_enrollment_id": str(enrollment.id),
                    "otp_admission_id": str(admission.id),
                },
            )
            return await self.slip(transfer, hints=hints)

    async def record_return_to_otp(self, actor, parent_id, body):
        """Transfer from the SC back to OTP under the arrived OTP -> SC parent transfer (P15)."""
        async with self.access.scoped_mutation(actor):
            user_id = actor.user.id
            await self._require_somewhere(user_id, CREATE)
            found = await self.db.get(ComponentTransfer, parent_id)
            if found is None:
                raise not_found()
            if not await self._holds_at(
                user_id,
                CREATE,
                [found.destination_location_id, found.origin_location_id],
            ):
                raise not_found()
            parent = await self._lock(found)
            from_code, to_code = await self._codes(parent)
            episode = await self.db.get(CmamEpisode, parent.episode_id)
            if (from_code, to_code) != (OUTPATIENT, INPATIENT) or parent.status != ARRIVED:
                raise transfer_error(
                    "TRANSFER_PARENT_INVALID",
                    "A return to OTP follows an arrived referral from OTP to stabilisation care.",
                )
            if episode.closed_on is not None:
                raise transfer_error(
                    "TRANSFER_EPISODE_CLOSED", "The child's CMAM Episode is closed."
                )
            if await self.cmam.has_transfer_in_status(episode.id):
                raise transfer_error(
                    "TRANSFER_ALREADY_RECORDED", "This child already has an unresolved transfer."
                )
            if await self.cmam.get_active_component_enrollment(episode.id, OUTPATIENT):
                raise transfer_error(
                    "TRANSFER_OTP_ENROLLMENT_ACTIVE",
                    "The child already has an active OTP enrollment in this Episode.",
                )
            onward = await self.db.scalar(
                select(ComponentTransfer.id).where(
                    ComponentTransfer.parent_transfer_id == parent.id,
                    ComponentTransfer.status != CANCELLED,
                )
            )
            if onward is not None:
                raise transfer_error(
                    "TRANSFER_ALREADY_RECORDED",
                    "A transfer back to OTP is already recorded for this stay.",
                )
            if body.transfer_date < parent.outcome_date:
                raise _date_error("The transfer date cannot precede the arrival at the SC.")
            if body.transfer_date > utc_now().date():
                raise _date_error("The transfer date cannot be in the future.")
            reasons = await self._reasons(
                (INPATIENT, OUTPATIENT), body.reason_codes, body.other_reason_as_recorded
            )
            await self._destination_location(body.destination_location_id)
            source = await self._component(INPATIENT)
            target = await self._component(OUTPATIENT)
            transfer = ComponentTransfer(
                episode_id=episode.id,
                from_component_id=source.id,
                to_component_id=target.id,
                parent_transfer_id=parent.id,
                origin_location_id=parent.destination_location_id,
                origin_name_as_recorded=parent.destination_name_as_recorded,
                status=PENDING,
                recorded_by_user_id=user_id,
                **self._row_fields(body),
                **await self._condition_refs(body.model_dump()),
            )
            await self._insert(transfer, reasons)
            await self._audit(
                EventCode.CMAM_TRANSFER_RECORDED,
                user_id,
                transfer,
                parent.destination_location_id or parent.origin_location_id,
            )
            return await self.slip(transfer)

    # Reading ------------------------------------------------------------------------------------

    async def list(self, actor, pagination: PaginationParams, filters):
        async with self.db.begin():
            user_id = actor.user.id
            await self._require_somewhere(user_id, READ)
            outgoing, incoming = await self._read_predicates(user_id)
            if filters.direction == "outgoing":
                visible = outgoing
            elif filters.direction == "incoming":
                visible = incoming
            else:
                visible = or_(outgoing, incoming)
            conditions = [visible]
            if filters.status is not None:
                conditions.append(ComponentTransfer.status == filters.status)
            if filters.patient_id is not None:
                # Filtering never confirms a hidden Patient: it only narrows visible transfers.
                conditions.append(
                    ComponentTransfer.episode_id.in_(
                        select(CmamEpisode.id).where(CmamEpisode.patient_id == filters.patient_id)
                    )
                )
            if filters.transfer_date_from is not None:
                conditions.append(ComponentTransfer.transfer_date >= filters.transfer_date_from)
            if filters.transfer_date_to is not None:
                conditions.append(ComponentTransfer.transfer_date <= filters.transfer_date_to)
            total = await self.db.scalar(
                self._scoped_query(func.count(ComponentTransfer.id)).where(*conditions)
            )
            source_enrollment = func.coalesce(
                ComponentTransfer.source_enrollment_id, ParentTransfer.source_enrollment_id
            )
            rows = (
                await self.db.execute(
                    self._scoped_query(
                        ComponentTransfer,
                        FromComponent.code,
                        ToComponent.code,
                        OriginLocation,
                        DestinationLocation,
                        Patient,
                        SourceAdmission,
                    )
                    .join(FromComponent, FromComponent.id == ComponentTransfer.from_component_id)
                    .join(ToComponent, ToComponent.id == ComponentTransfer.to_component_id)
                    .outerjoin(
                        OriginLocation, OriginLocation.id == ComponentTransfer.origin_location_id
                    )
                    .outerjoin(
                        DestinationLocation,
                        DestinationLocation.id == ComponentTransfer.destination_location_id,
                    )
                    .join(CmamEpisode, CmamEpisode.id == ComponentTransfer.episode_id)
                    .join(Patient, Patient.id == CmamEpisode.patient_id)
                    .outerjoin(
                        SourceAdmission,
                        SourceAdmission.component_enrollment_id == source_enrollment,
                    )
                    .options(joinedload(Patient.sex))
                    .where(*conditions)
                    .order_by(ComponentTransfer.transfer_date.desc(), ComponentTransfer.id.desc())
                    .offset(pagination.offset)
                    .limit(pagination.page_size)
                )
            ).all()
            items = [
                TransferListItem(
                    id=transfer.id,
                    status=transfer.status,
                    from_component_code=from_code,
                    to_component_code=to_code,
                    transfer_date=transfer.transfer_date,
                    outcome_date=transfer.outcome_date,
                    days_since_transfer=self._days_since(transfer),
                    origin=self._place(
                        transfer.origin_location_id, origin, transfer.origin_name_as_recorded
                    ),
                    destination=self._place(
                        transfer.destination_location_id,
                        destination,
                        transfer.destination_name_as_recorded,
                    ),
                    child=self._child(patient, admission),
                    otp_registration_number=admission.otp_registration_number
                    if admission
                    else None,
                )
                for transfer, from_code, to_code, origin, destination, patient, admission in rows
            ]
            return TransferPage(items=items, total=total, **pagination.model_dump())

    async def detail(self, actor, transfer_id):
        """The transfer slip. Opening it without otherwise seeing the Patient is cross-site
        access to a child's record and writes CMAM.TRANSFER_SLIP_VIEWED in this transaction."""
        async with self.db.begin():
            user_id = actor.user.id
            transfer = await self._find(
                user_id, transfer_id, (READ, "origin"), (READ, "destination")
            )
            predicate = await visible_patient_predicate(self.access, user_id, allow_empty=True)
            patient_visible = await self.db.scalar(
                select(Patient.id)
                .join(CmamEpisode, CmamEpisode.patient_id == Patient.id)
                .where(CmamEpisode.id == transfer.episode_id, predicate)
            )
            if patient_visible is None:
                await self._audit(
                    EventCode.CMAM_TRANSFER_SLIP_VIEWED,
                    user_id,
                    transfer,
                    transfer.destination_location_id,
                )
            return await self.slip(transfer)

    # Receiving ----------------------------------------------------------------------------------

    async def receive_by_admission(self, actor, transfer_id, body):
        """Receive the child at the destination OTP in the same Episode (Table 4.2 old case)."""
        async with self.access.scoped_mutation(actor):
            user_id = actor.user.id
            found = await self._find(user_id, transfer_id, (RECEIVE, "destination"))
            transfer = await self._lock(found)
            await self._require_side(user_id, transfer, ((RECEIVE, "destination"),))
            from_code, to_code = await self._codes(transfer)
            if to_code != OUTPATIENT or transfer.destination_location_id is None:
                raise transfer_error(
                    "TRANSFER_RECEIVE_NOT_ALLOWED",
                    "Only a transfer to a registered OTP site is received by OTP admission.",
                )
            await self.access.require(
                user_id, OTP_ADMISSIONS_CREATE, transfer.destination_location_id
            )
            require_transition(transfer.status, ARRIVED)
            require_form_version(body.form_version)
            if body.admission_date < transfer.transfer_date:
                raise _date_error("The admission date cannot precede the transfer date.")
            values = body.model_dump()
            expected = INBOUND_ENTRY_SUBTYPE[from_code]
            values["entry_category_code"] = values["entry_category_code"] or INBOUND_ENTRY_CATEGORY
            values["entry_subtype_code"] = values["entry_subtype_code"] or expected
            if (
                values["entry_category_code"] != INBOUND_ENTRY_CATEGORY
                or values["entry_subtype_code"] != expected
            ):
                raise transfer_error(
                    "TRANSFER_ENTRY_MISMATCH",
                    f"A child received through this transfer is an {INBOUND_ENTRY_CATEGORY} with "
                    f"sub-type {expected} (Table 4.2).",
                    400,
                )
            episode = await self.db.get(CmamEpisode, transfer.episode_id)
            patient = await self.db.scalar(
                select(Patient).where(Patient.id == episode.patient_id).with_for_update()
            )
            create = OtpAdmissionCreate(
                **values,
                patient_id=patient.id,
                service_location_id=transfer.destination_location_id,
            )
            admission = await self.admissions.create_admission(
                actor, create, patient, inbound=transfer
            )
            transfer.status = ARRIVED
            transfer.outcome_date = body.admission_date
            transfer.outcome_recorded_by_user_id = user_id
            transfer.updated_at = utc_now()
            await self.db.flush()
            await self._audit(
                EventCode.CMAM_TRANSFER_OUTCOME_RECORDED,
                user_id,
                transfer,
                transfer.destination_location_id,
                {"otp_admission_id": str(admission.id)},
            )
            slip = await self.slip(transfer)
            return TransferReceived(
                transfer=slip,
                admission=admission,
                new_episode_opened=admission.episode.id != transfer.episode_id,
                registration_number_on_slip=slip.otp_registration_number,
            )

    async def _outcome_target(self, actor, transfer_id, checks):
        user_id = actor.user.id
        found = await self._find(user_id, transfer_id, *checks)
        return user_id, await self._lock(found)

    async def _check_outcome_date(self, transfer, value):
        if value < transfer.transfer_date:
            raise _date_error("The outcome date cannot precede the transfer date.")
        if value > utc_now().date():
            raise _date_error("The outcome date cannot be in the future.")

    async def _set_outcome(self, transfer, status, outcome_date, user_id):
        transfer.status = status
        transfer.outcome_date = outcome_date
        transfer.outcome_recorded_by_user_id = user_id
        transfer.updated_at = utc_now()
        await self.db.flush()

    async def record_arrival(self, actor, transfer_id, body):
        """Arrival at the SC, or at a facility not in the system (P15, P20)."""
        async with self.access.scoped_mutation(actor):
            user_id, transfer = await self._outcome_target(
                actor, transfer_id, ((RECEIVE, "destination"), (RECORD_OUTCOME, "origin"))
            )
            await self._require_side(
                user_id, transfer, ((RECEIVE, "destination"), (RECORD_OUTCOME, "origin"))
            )
            _, to_code = await self._codes(transfer)
            if to_code == OUTPATIENT and transfer.destination_location_id is not None:
                raise transfer_error(
                    "TRANSFER_RECEIVE_BY_ADMISSION",
                    "A child transferred to a registered OTP is received by OTP admission.",
                )
            require_transition(transfer.status, ARRIVED)
            await self._check_outcome_date(transfer, body.arrived_on)
            await self._set_outcome(transfer, ARRIVED, body.arrived_on, user_id)
            await self._audit(
                EventCode.CMAM_TRANSFER_OUTCOME_RECORDED,
                user_id,
                transfer,
                transfer.destination_location_id or transfer.origin_location_id,
            )
            return await self.slip(transfer)

    async def _require_side(self, user_id, transfer, checks):
        """Re-check the permission at the locked row's current locations (a redirect may race)."""
        for permission, side in checks:
            if side == "origin":
                locations = await self._origin_side(transfer)
            else:
                locations = (
                    [transfer.destination_location_id]
                    if transfer.status in DESTINATION_VISIBLE
                    else []
                )
            if await self._holds_at(user_id, permission, locations):
                return
        raise not_found()

    async def record_not_arrived(self, actor, transfer_id, body):
        """Missing patient (2010 p.48), recorded by staff only; no lifecycle effect (P13, P14)."""
        async with self.access.scoped_mutation(actor):
            checks = ((RECORD_OUTCOME, "origin"), (RECEIVE, "destination"))
            user_id, transfer = await self._outcome_target(actor, transfer_id, checks)
            await self._require_side(user_id, transfer, checks)
            if transfer.status != PENDING:
                raise transfer_error(
                    "TRANSFER_STATUS_INVALID",
                    "Only a pending transfer can be recorded as not arrived.",
                )
            if body.recorded_on is not None:
                await self._check_outcome_date(transfer, body.recorded_on)
            await self._set_outcome(transfer, NOT_ARRIVED, body.recorded_on, user_id)
            await self._audit(
                EventCode.CMAM_TRANSFER_OUTCOME_RECORDED,
                user_id,
                transfer,
                transfer.origin_location_id or transfer.destination_location_id,
            )
            return await self.slip(transfer)

    async def record_death_in_transit(self, actor, transfer_id, body):
        """Death before arrival (P16): from OTP an OTP exit "died"; from the SC an outcome only."""
        async with self.access.scoped_mutation(actor):
            checks = ((RECORD_OUTCOME, "origin"),)
            user_id, transfer = await self._outcome_target(actor, transfer_id, checks)
            await self._require_side(user_id, transfer, checks)
            require_transition(transfer.status, DIED_IN_TRANSIT)
            from_otp = transfer.source_enrollment_id is not None
            if from_otp:
                await self.access.require(user_id, OTP_EXITS_CREATE, transfer.origin_location_id)
            elif body.cause_of_death_as_recorded is not None:
                raise transfer_error(
                    "TRANSFER_FIELD_NOT_ALLOWED",
                    "A death in transit from the SC creates no OTP exit, so no cause of death "
                    "is stored here; write it in the comments if staff recorded it.",
                    400,
                )
            await self._check_outcome_date(transfer, body.died_on)
            episode = await self.db.get(CmamEpisode, transfer.episode_id, populate_existing=True)
            after_closure = episode.closed_on is not None
            if after_closure:
                # Stage 17 (P29, O38): staff closed the Episode manually after "not arrived".
                # The death is recorded; the Episode stays closed and is never reopened.
                if transfer.status != NOT_ARRIVED:
                    raise transfer_error(
                        "TRANSFER_EPISODE_CLOSED",
                        "The child's CMAM Episode is closed; a death in transit cannot be "
                        "recorded.",
                    )
                # A later Episode means the child reached care again. Nothing about it is named.
                if await self._later_episode_exists(episode):
                    raise transfer_error(
                        "TRANSFER_DEATH_NOT_ALLOWED",
                        "A death in transit cannot be recorded for this transfer.",
                    )
            await self._set_outcome(transfer, DIED_IN_TRANSIT, body.died_on, user_id)
            transfer.death_recorded_after_closure = after_closure
            if from_otp:
                row = await self._source_admission_row(transfer, lock=True)
                await self.exits.record_death_in_transit(
                    user_id,
                    row,
                    body.died_on,
                    body.cause_of_death_as_recorded,
                    after_closure=after_closure,
                )
            elif after_closure:
                # The close date moves only when the death is later than the closure.
                if body.died_on > episode.closed_on:
                    await self.cmam.correct_episode_close_date(episode.id, body.died_on, user_id)
            elif not await self.cmam.has_active_enrollment(episode.id):
                await self.cmam.close_episode(episode.id, body.died_on, user_id)
                transfer.episode_closed_by_outcome = True
                await self.db.flush()
            await self._audit(
                EventCode.CMAM_TRANSFER_OUTCOME_RECORDED,
                user_id,
                transfer,
                transfer.origin_location_id or transfer.destination_location_id,
            )
            return await self.slip(transfer)

    async def _later_episode_exists(self, episode):
        return (
            await self.db.scalar(
                select(CmamEpisode.id)
                .where(
                    CmamEpisode.patient_id == episode.patient_id,
                    CmamEpisode.id != episode.id,
                    CmamEpisode.opened_on >= episode.opened_on,
                )
                .limit(1)
            )
            is not None
        )

    async def cancel(self, actor, transfer_id, body):
        """Cancel an unresolved transfer (P12). From OTP the same enrollment is restored."""
        async with self.access.scoped_mutation(actor):
            checks = ((RECORD_OUTCOME, "origin"),)
            user_id, transfer = await self._outcome_target(actor, transfer_id, checks)
            await self._require_side(user_id, transfer, checks)
            require_transition(transfer.status, CANCELLED)
            await self._check_outcome_date(transfer, body.cancelled_on)
            if transfer.source_enrollment_id is not None:
                await self.cmam.reinstate_component_enrollment(
                    transfer.source_enrollment_id, user_id
                )
            transfer.cancellation_reason_as_recorded = body.cancellation_reason_as_recorded
            await self._set_outcome(transfer, CANCELLED, body.cancelled_on, user_id)
            await self._audit(
                EventCode.CMAM_TRANSFER_OUTCOME_RECORDED,
                user_id,
                transfer,
                transfer.origin_location_id or transfer.destination_location_id,
            )
            return await self.slip(transfer)

    # Correction ---------------------------------------------------------------------------------

    async def correct(self, actor, transfer_id, body):
        async with self.access.scoped_mutation(actor):
            checks = ((CORRECT, "origin"),)
            user_id, transfer = await self._outcome_target(actor, transfer_id, checks)
            await self._require_side(user_id, transfer, checks)
            if transfer.updated_at != body.expected_updated_at:
                raise transfer_error(
                    "TRANSFER_VERSION_CONFLICT",
                    "The transfer changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            from_code, to_code = await self._codes(transfer)
            movement = (from_code, to_code)
            from_otp = transfer.source_enrollment_id is not None
            refused = transfer.status == REFUSED
            row = await self._source_admission_row(transfer, lock=from_otp)
            changed = []
            today = utc_now().date()

            def not_allowed(field, why):
                return transfer_error(
                    "TRANSFER_FIELD_NOT_ALLOWED", f"{field} cannot be corrected: {why}.", 400
                )

            if "refusal_reason_as_recorded" in changes and not refused:
                raise not_allowed("refusal_reason_as_recorded", "the transfer is not a refusal")
            if "cancellation_reason_as_recorded" in changes and (
                transfer.status != CANCELLED or changes["cancellation_reason_as_recorded"] is None
            ):
                raise not_allowed(
                    "cancellation_reason_as_recorded", "it is kept, non-blank, on cancelled rows"
                )
            if "follow_up_visit_id" in changes and not from_otp:
                raise not_allowed("follow_up_visit_id", "a return from the SC has no OTP visit")
            if "outcome_date" in changes and not (
                transfer.status == ARRIVED
                and (to_code == INPATIENT or transfer.destination_location_id is None)
            ):
                raise not_allowed(
                    "outcome_date",
                    "only the arrival date at the SC or at an unregistered facility is "
                    "corrected here",
                )
            if "died_on" in changes and transfer.status != DIED_IN_TRANSIT:
                raise not_allowed("died_on", "the transfer is not a death in transit")
            destination_fields = {"destination_location_id", "destination_name_as_recorded"}
            if destination_fields & set(changes) and transfer.status not in UNRESOLVED:
                raise not_allowed("destination", "the transfer is resolved")

            # Dates ---------------------------------------------------------------------------
            new_transfer_date = changes.get("transfer_date", transfer.transfer_date)
            new_outcome = changes.get("died_on", changes.get("outcome_date", transfer.outcome_date))
            if "transfer_date" in changes:
                if new_transfer_date > today:
                    raise _date_error("The transfer date cannot be in the future.")
                if row is not None and from_otp and new_transfer_date < row[1].enrolled_on:
                    raise _date_error("The transfer date cannot precede the OTP admission date.")
                if from_otp and not refused:
                    latest = await self._latest_visit(row[0].id)
                    if latest is not None and new_transfer_date < latest:
                        raise _date_error(
                            "The transfer date cannot precede the latest recorded follow-up visit."
                        )
                if transfer.parent_transfer_id is not None:
                    parent = await self.db.get(ComponentTransfer, transfer.parent_transfer_id)
                    if new_transfer_date < parent.outcome_date:
                        raise _date_error("The transfer date cannot precede the arrival at the SC.")
            if {"outcome_date", "died_on"} & set(changes) and new_outcome > today:
                raise _date_error("The outcome date cannot be in the future.")
            if new_outcome is not None and new_outcome < new_transfer_date:
                raise _date_error("The outcome date cannot precede the transfer date.")
            if "outcome_date" in changes or "transfer_date" in changes:
                onward = await self.db.scalar(
                    select(func.min(ComponentTransfer.transfer_date)).where(
                        ComponentTransfer.parent_transfer_id == transfer.id,
                        ComponentTransfer.status != CANCELLED,
                    )
                )
                if onward is not None and new_outcome is not None and new_outcome > onward:
                    raise _date_error(
                        "The arrival at the SC cannot follow the transfer back to OTP."
                    )

            # Reasons, destination, references ------------------------------------------------
            if "reason_codes" in changes or "other_reason_as_recorded" in changes:
                codes = changes.get("reason_codes")
                if codes is None:
                    codes = [
                        value.code
                        for value in await self.db.scalars(
                            select(ReferenceValue)
                            .join(
                                ComponentTransferReason,
                                ComponentTransferReason.reason_id == ReferenceValue.id,
                            )
                            .where(ComponentTransferReason.transfer_id == transfer.id)
                        )
                    ]
                other = changes.get("other_reason_as_recorded", transfer.other_reason_as_recorded)
                values = await self._reasons(movement, codes, other, refusal=refused)
                if "reason_codes" in changes:
                    current = set(
                        await self.db.scalars(
                            select(ComponentTransferReason.reason_id).where(
                                ComponentTransferReason.transfer_id == transfer.id
                            )
                        )
                    )
                    wanted = {value.id for value in values}
                    if current != wanted:
                        for reason in await self.db.scalars(
                            select(ComponentTransferReason).where(
                                ComponentTransferReason.transfer_id == transfer.id,
                                ComponentTransferReason.reason_id.not_in(wanted),
                            )
                        ):
                            await self.db.delete(reason)
                        for reason_id in wanted - current:
                            self.db.add(
                                ComponentTransferReason(
                                    transfer_id=transfer.id, reason_id=reason_id
                                )
                            )
                        changed.append("reason_codes")
                    changes.pop("reason_codes")
            if destination_fields & set(changes):
                location = await self._destination_location(changes.get("destination_location_id"))
                if (
                    to_code == OUTPATIENT
                    and from_code == OUTPATIENT
                    and location is not None
                    and location.id == transfer.origin_location_id
                ):
                    raise transfer_error(
                        "TRANSFER_DESTINATION_INVALID",
                        "A transfer to another OTP must go to a different location.",
                        400,
                    )
                changes["destination_location_id"] = changes.get("destination_location_id")
                changes["destination_name_as_recorded"] = changes.get(
                    "destination_name_as_recorded"
                )
            hints = []
            if "follow_up_visit_id" in changes:
                hints = await self._visit_hints(
                    changes["follow_up_visit_id"],
                    row[0].id,
                    VISIT_OUTCOME_HINT.get(REFUSED if refused else to_code)
                    if from_code == OUTPATIENT
                    else None,
                )
            changes.update(await self._condition_refs(changes))
            changes.pop("oedema_code", None)
            changes.pop("appetite_test_code", None)
            died_on = changes.pop("died_on", None)
            if died_on is not None:
                changes["outcome_date"] = died_on

            # Apply ---------------------------------------------------------------------------
            for field, value in changes.items():
                if getattr(transfer, field) != value:
                    setattr(transfer, field, value)
                    changed.append(field)
            if not changed:
                return await self.slip(transfer)
            if (
                "transfer_date" in changed
                and from_otp
                and transfer.status in (PENDING, NOT_ARRIVED, ARRIVED)
            ):
                await self.cmam.correct_component_enrollment_end_date(
                    transfer.source_enrollment_id, transfer.transfer_date, user_id
                )
            if "outcome_date" in changed and transfer.status == DIED_IN_TRANSIT:
                if from_otp:
                    await self.exits.correct_death_in_transit_date(
                        user_id,
                        row,
                        transfer.outcome_date,
                        after_closure=transfer.death_recorded_after_closure,
                    )
                elif transfer.episode_closed_by_outcome:
                    await self.cmam.correct_episode_close_date(
                        transfer.episode_id, transfer.outcome_date, user_id
                    )
                elif transfer.death_recorded_after_closure:
                    # Stage 17 (P29): move the manual closure later when needed, never earlier.
                    episode = await self.db.get(
                        CmamEpisode, transfer.episode_id, populate_existing=True
                    )
                    if transfer.outcome_date > episode.closed_on:
                        await self.cmam.correct_episode_close_date(
                            episode.id, transfer.outcome_date, user_id
                        )
            transfer.updated_at = utc_now()
            await self.db.flush()
            await self._audit(
                EventCode.CMAM_TRANSFER_CORRECTED,
                user_id,
                transfer,
                transfer.origin_location_id or transfer.destination_location_id,
                {"changed_fields": sorted(changed)},
            )
            return await self.slip(transfer, hints=hints)
