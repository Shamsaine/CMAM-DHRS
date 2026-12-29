"""OTP exit (discharge) recording, Episode closure and patient OTP history (Stage 15).

Staff choose the Table 7.2 discharge category (2010, p.66); nothing here derives, suggests or
validates it from measurements, visits or rule values (decision register P1). Recording an exit
ends the outpatient_care enrollment and, when no other enrollment of the Episode is active, closes
the Episode in the same transaction (P2). There is no delete and no undo (P6).
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, joinedload

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.models import (
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ProgrammeComponent,
)
from cmam_dhrs.modules.cmam.service import CmamService
from cmam_dhrs.modules.otp.attendance import last_attended_on, latest_attended_visit_date
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.exit_schemas import (
    OtpAdmissionHistoryItem,
    OtpAdmissionHistoryPage,
    OtpExitCorrection,
    OtpExitCreate,
    OtpExitDetail,
    OtpExitFollowUpReportView,
    OtpExitHint,
    OtpExitView,
    OtpHistoryEpisode,
    OtpHistoryExit,
    OtpHistoryTransfer,
)
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpExitFollowUpReport,
    OtpExitRecord,
    OtpFollowUpVisit,
)
from cmam_dhrs.modules.otp.readmission import patient_admissions
from cmam_dhrs.modules.otp.references import choice, resolve_reference
from cmam_dhrs.modules.otp.service import READ as ADMISSIONS_READ
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "otp.exits.read"
CREATE = "otp.exits.create"
CORRECT = "otp.exits.correct"
TRANSFERS_READ = "transfers.read"
EXIT_SET = "ng_otp_exit_category"
# Free-text fields allowed only with one category (Ch 7, p.67: causes of death, reasons for
# defaulting). A category change that would leave one set is refused unless it is cleared.
CATEGORY_ONLY_FIELDS = {
    "cause_of_death_as_recorded": "died",
    "default_reason_as_recorded": "defaulter",
    # Stage 17 (P23): 2016 7.1 (p.80) "Defaulter-Confirmed"; a date means confirmed.
    "defaulter_confirmed_on": "defaulter",
}
# Stage 17 (P24): while a death report is active these exit fields are locked; withdraw it first.
FOLLOW_UP_LOCKED_FIELDS = {"exit_category_code", "exit_date", "defaulter_confirmed_on"}


class OtpExitService:
    """Admission-scoped OTP exits in the caller-owned request transaction."""

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.cmam = CmamService(db)
        self.visits = OtpFollowUpVisitService(db, settings)
        self.admissions = self.visits.admissions

    # Loading ---------------------------------------------------------------------------------

    async def _exit_for_admission(self, admission_id, *, lock=False):
        query = (
            select(OtpExitRecord)
            .options(joinedload(OtpExitRecord.exit_category))
            .where(OtpExitRecord.otp_admission_id == admission_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(of=OtpExitRecord)
        return await self.db.scalar(query)

    async def _admission_id_of_exit(self, user_id, exit_id, permission):
        """Resolve an exit to its admission within the caller's scope (404 when hidden)."""
        query = (
            self.admissions.record_query()
            .join(OtpExitRecord, OtpExitRecord.otp_admission_id == OtpAdmission.id)
            .where(OtpExitRecord.id == exit_id, *await self.visits.scope(user_id, permission))
        )
        row = (await self.db.execute(query)).first()
        if row is None:
            raise otp_error("OTP_EXIT_NOT_FOUND", "OTP exit record not found.", 404)
        return row[0].id

    async def _locked_admission(self, user_id, admission_id, permission):
        """Scoped admission row, taken in the closure lock order (Patient, Episode, rows)."""
        row = await self.visits.visible_admission(user_id, admission_id, permission)
        _, _, episode, patient, _, _ = row
        await self.cmam.lock_for_episode_closure(patient.id, episode.id)
        query = (
            self.admissions.record_query()
            .where(OtpAdmission.id == admission_id)
            .with_for_update(of=[OtpAdmission, ComponentEnrollment])
            .execution_options(populate_existing=True)
        )
        return (await self.db.execute(query)).first()

    # Views -----------------------------------------------------------------------------------

    async def _hints(self, record):
        """Consistency hints only: compares the final visit's recorded outcome, nothing else."""
        if record.final_visit_id is None:
            return []
        outcome = await self.db.scalar(
            select(ReferenceValue.code)
            .join(OtpFollowUpVisit, OtpFollowUpVisit.visit_outcome_id == ReferenceValue.id)
            .where(OtpFollowUpVisit.id == record.final_visit_id)
        )
        if outcome is None or outcome == record.exit_category.code:
            return []
        return [
            OtpExitHint(
                code="FINAL_VISIT_OUTCOME_DIFFERS",
                message=(
                    "The outcome recorded on the final visit differs from the exit category. "
                    "The exit was saved as entered; check both records."
                ),
            )
        ]

    async def _reports(self, record):
        return list(
            await self.db.scalars(
                select(OtpExitFollowUpReport)
                .where(OtpExitFollowUpReport.otp_exit_record_id == record.id)
                .order_by(OtpExitFollowUpReport.created_at, OtpExitFollowUpReport.id)
                .execution_options(populate_existing=True)
            )
        )

    async def active_report(self, record, *, lock=False):
        query = (
            select(OtpExitFollowUpReport)
            .where(
                OtpExitFollowUpReport.otp_exit_record_id == record.id,
                OtpExitFollowUpReport.withdrawn_on.is_(None),
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update()
        return await self.db.scalar(query)

    @staticmethod
    def confirmation(record):
        if record.exit_category.code != "defaulter":
            return None
        return "confirmed" if record.defaulter_confirmed_on is not None else "unconfirmed"

    async def _view(self, record, reports=None):
        reports = await self._reports(record) if reports is None else reports
        active = next((report for report in reports if report.withdrawn_on is None), None)
        return OtpExitView(
            id=record.id,
            otp_admission_id=record.otp_admission_id,
            exit_category=choice(record.exit_category),
            exit_date=record.exit_date,
            final_visit_id=record.final_visit_id,
            discharge_rutf_sachets=record.discharge_rutf_sachets,
            referred_to_sfp=record.referred_to_sfp,
            cause_of_death_as_recorded=record.cause_of_death_as_recorded,
            default_reason_as_recorded=record.default_reason_as_recorded,
            defaulter_confirmed_on=record.defaulter_confirmed_on,
            defaulter_confirmation=self.confirmation(record),
            death_report=(
                OtpExitFollowUpReportView.model_validate(active) if active is not None else None
            ),
            episode_closed_by_exit=record.episode_closed_by_exit,
            recorded_by_user_id=record.recorded_by_user_id,
            hints=await self._hints(record),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def _detail(self, admission_id, record):
        # Reload so the embedded admission shows the ended enrollment and closed Episode.
        row = (
            await self.db.execute(
                self.admissions.record_query()
                .where(OtpAdmission.id == admission_id)
                .execution_options(populate_existing=True)
            )
        ).first()
        reports = await self._reports(record)
        return OtpExitDetail(
            **(await self._view(record, reports)).model_dump(),
            withdrawn_death_reports=[
                OtpExitFollowUpReportView.model_validate(report)
                for report in reports
                if report.withdrawn_on is not None
            ],
            admission=self.admissions.to_detail(row),
        )

    # Validation ------------------------------------------------------------------------------

    async def _category(self, code):
        try:
            return await resolve_reference(self.db, "exit_category_code", code, EXIT_SET)
        except ApplicationError as exc:
            raise otp_error(
                "OTP_EXIT_CATEGORY_INVALID",
                "Select an exit category from Table 7.2: recovered, defaulter, died or "
                "non_recovered. Transfers and refusal of transfer are not exits.",
                400,
            ) from exc

    @staticmethod
    def _check_category_fields(category_code, values):
        for field, required_category in CATEGORY_ONLY_FIELDS.items():
            if values.get(field) is not None and category_code != required_category:
                raise otp_error(
                    "OTP_EXIT_FIELD_NOT_ALLOWED",
                    f"{field} is recorded only for the {required_category} exit category.",
                    400,
                )

    async def _latest_visit_date(self, admission_id):
        return await self.db.scalar(
            select(func.max(OtpFollowUpVisit.visit_date)).where(
                OtpFollowUpVisit.otp_admission_id == admission_id
            )
        )

    async def _validate_exit_date(self, exit_date, admission, enrollment, patient_id, category):
        def invalid(message):
            return otp_error("OTP_EXIT_DATE_INVALID", message, 400)

        if exit_date < enrollment.enrolled_on:
            raise invalid("Exit date cannot precede the OTP admission date.")
        if exit_date > utc_now().date():
            raise invalid("An OTP exit date cannot be in the future.")
        if category == "died":
            # Stage 17 (P30): a child may have died before the absences were recorded, so the
            # date of death is bounded only by visits whose outcome is not absent or defaulter.
            latest_visit = await latest_attended_visit_date(self.db, admission.id)
            if latest_visit is not None and exit_date < latest_visit:
                raise invalid(
                    "The date of death cannot precede the latest follow-up visit that was not "
                    "recorded as an absence."
                )
        else:
            latest_visit = await self._latest_visit_date(admission.id)
            if latest_visit is not None and exit_date < latest_visit:
                raise invalid("Exit date cannot precede the latest recorded follow-up visit.")
        later_admission = await self.db.scalar(
            select(func.min(ComponentEnrollment.enrolled_on))
            .join(OtpAdmission, OtpAdmission.component_enrollment_id == ComponentEnrollment.id)
            .where(
                OtpAdmission.id.in_(patient_admissions(patient_id)),
                OtpAdmission.id != admission.id,
                ComponentEnrollment.enrolled_on >= enrollment.enrolled_on,
            )
        )
        if later_admission is not None and exit_date > later_admission:
            raise invalid("Exit date cannot fall after the Patient's next OTP admission.")

    async def _validate_confirmation(self, confirmed_on, admission):
        """Defaulter-Confirmed date (P23): not before the last attendance, not in the future.

        It may precede the exit date: a home visit after the second absence can find the child
        alive. Nothing fills it automatically; a home visit result does not.
        """
        if confirmed_on is None:
            return
        attended = await last_attended_on(self.db, admission.id)
        if confirmed_on > utc_now().date() or (attended is not None and confirmed_on < attended):
            raise otp_error(
                "OTP_EXIT_CONFIRMATION_DATE_INVALID",
                "defaulter_confirmed_on cannot be in the future or precede the child's last "
                "recorded attendance.",
                400,
            )

    async def _validate_final_visit(self, visit_id, admission_id):
        if visit_id is None:
            return
        owner = await self.db.scalar(
            select(OtpFollowUpVisit.otp_admission_id).where(OtpFollowUpVisit.id == visit_id)
        )
        if owner != admission_id:
            raise otp_error(
                "OTP_EXIT_FINAL_VISIT_INVALID",
                "final_visit_id must be a follow-up visit of the same OTP admission.",
                400,
            )

    @staticmethod
    def _audit_details(record, admission, patient, enrollment, episode, changed_fields=None):
        # Identifiers, exit date and whether the Episode closed only: never the exit category
        # (it reveals death), never free text, clinical values or HIV data.
        details = {
            "otp_exit_record_id": str(record.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
            "component_enrollment_id": str(enrollment.id),
            "episode_id": str(episode.id),
            "exit_date": record.exit_date.isoformat(),
            "episode_closed": record.episode_closed_by_exit,
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(changed_fields)
        return details

    # Workflows -------------------------------------------------------------------------------

    async def create(self, actor, admission_id, body: OtpExitCreate):
        async with self.access.scoped_mutation(actor):
            row = await self._locked_admission(actor.user.id, admission_id, CREATE)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CREATE, location.id)
            if await self._exit_for_admission(admission.id) is not None:
                raise otp_error(
                    "OTP_EXIT_ALREADY_EXISTS", "This OTP admission already has an exit."
                )
            if enrollment.ended_on is not None or episode.closed_on is not None:
                raise otp_error(
                    "OTP_EXIT_ENROLLMENT_ENDED",
                    "An OTP exit requires an open CMAM Episode and an active OTP enrollment.",
                )
            category = await self._category(body.exit_category_code)
            self._check_category_fields(category.code, body.model_dump())
            await self._validate_exit_date(
                body.exit_date, admission, enrollment, patient.id, category.code
            )
            await self._validate_confirmation(body.defaulter_confirmed_on, admission)
            await self._validate_final_visit(body.final_visit_id, admission.id)
            record = OtpExitRecord(
                otp_admission_id=admission.id,
                exit_category_id=category.id,
                exit_category=category,
                recorded_by_user_id=actor.user.id,
                **body.model_dump(exclude={"exit_category_code"}),
            )
            self.db.add(record)
            try:
                await self.db.flush()
            except IntegrityError as exc:
                constraint = getattr(exc.orig, "constraint_name", None) or getattr(
                    getattr(exc.orig, "diag", None), "constraint_name", None
                )
                if constraint != "uq_otp_exit_records_otp_admission_id":
                    raise
                raise otp_error(
                    "OTP_EXIT_ALREADY_EXISTS", "This OTP admission already has an exit."
                ) from exc
            await self.cmam.end_component_enrollment(enrollment.id, record.exit_date, actor.user.id)
            # P2: every discharge category closes the Episode unless another component
            # enrollment (for example SFP) is still active; then the Episode stays open.
            if not await self.cmam.has_active_enrollment(episode.id):
                await self.cmam.close_episode(episode.id, record.exit_date, actor.user.id)
                record.episode_closed_by_exit = True
                await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_EXIT_RECORDED,
                actor_user_id=actor.user.id,
                resource_type="otp_exit_record",
                resource_id=record.id,
                location_id=location.id,
                details=self._audit_details(record, admission, patient, enrollment, episode),
            )
            return await self._detail(admission.id, record)

    async def by_admission(self, actor, admission_id):
        async with self.db.begin():
            row = await self.visits.visible_admission(actor.user.id, admission_id, READ)
            record = await self._exit_for_admission(row[0].id)
            if record is None:
                raise otp_error("OTP_EXIT_NOT_FOUND", "OTP exit record not found.", 404)
            return await self._detail(row[0].id, record)

    async def detail(self, actor, exit_id):
        async with self.db.begin():
            admission_id = await self._admission_id_of_exit(actor.user.id, exit_id, READ)
            return await self._detail(admission_id, await self._exit_for_admission(admission_id))

    async def correct(self, actor, exit_id, body: OtpExitCorrection):
        async with self.access.scoped_mutation(actor):
            admission_id = await self._admission_id_of_exit(actor.user.id, exit_id, READ)
            row = await self._locked_admission(actor.user.id, admission_id, READ)
            admission, enrollment, episode, patient, _, location = row
            await self.access.require(actor.user.id, CORRECT, location.id)
            record = await self._exit_for_admission(admission.id, lock=True)
            if record.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_EXIT_VERSION_CONFLICT",
                    "The exit record changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            # Stage 16: a death in transit is recorded and dated through its transfer; only the
            # cause of death (and other details) may be corrected here.
            if {"exit_date", "exit_category_code"} & set(
                changes
            ) and await self.managed_by_transfer(enrollment.id):
                raise otp_error(
                    "OTP_EXIT_MANAGED_BY_TRANSFER",
                    "This exit records a death in transit. Correct its date through the transfer.",
                )
            # Stage 17 (P24): later news is reported, an error is corrected. While a death report
            # is active the facts it depends on are locked.
            if FOLLOW_UP_LOCKED_FIELDS & set(changes) and await self.active_report(record):
                raise otp_error(
                    "OTP_EXIT_FOLLOW_UP_ACTIVE",
                    "A death report is recorded for this exit. Withdraw it before correcting the "
                    "exit category, exit date or defaulter confirmation.",
                )
            category = record.exit_category
            if "exit_category_code" in changes:
                category = await self._category(changes.pop("exit_category_code"))
            final = {
                field: changes.get(field, getattr(record, field)) for field in CATEGORY_ONLY_FIELDS
            }
            self._check_category_fields(category.code, final)
            # Stage 17 fix B: a change to or from "died" re-validates the final date against the
            # final category even when exit_date is not in the request.
            died_changed = (category.code == "died") != (record.exit_category.code == "died")
            if "exit_date" in changes or died_changed:
                await self._validate_exit_date(
                    changes.get("exit_date", record.exit_date),
                    admission,
                    enrollment,
                    patient.id,
                    category.code,
                )
            if "defaulter_confirmed_on" in changes:
                await self._validate_confirmation(changes["defaulter_confirmed_on"], admission)
            if "exit_date" in changes:
                # An Episode closed later by another workflow (for example the SFP exit after
                # this one) keeps its date; the OTP exit cannot move past it.
                if (
                    episode.closed_on is not None
                    and not record.episode_closed_by_exit
                    and changes["exit_date"] > episode.closed_on
                ):
                    raise otp_error(
                        "OTP_EXIT_DATE_INVALID",
                        "Exit date cannot fall after the closure of its CMAM Episode.",
                        400,
                    )
            if "final_visit_id" in changes:
                await self._validate_final_visit(changes["final_visit_id"], admission.id)

            changed_fields = []
            if category.id != record.exit_category_id:
                record.exit_category_id = category.id
                record.exit_category = category
                changed_fields.append("exit_category_code")
            for field, value in changes.items():
                if getattr(record, field) != value:
                    setattr(record, field, value)
                    changed_fields.append(field)
            if not changed_fields:
                return await self._detail(admission.id, record)
            if "exit_date" in changed_fields:
                await self.cmam.correct_component_enrollment_end_date(
                    enrollment.id, record.exit_date, actor.user.id
                )
                if record.episode_closed_by_exit:
                    await self.cmam.correct_episode_close_date(
                        episode.id, record.exit_date, actor.user.id
                    )
            record.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_EXIT_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_exit_record",
                resource_id=record.id,
                location_id=location.id,
                details=self._audit_details(
                    record, admission, patient, enrollment, episode, changed_fields
                ),
            )
            return await self._detail(admission.id, record)

    async def _history_transfers(self, admissions, enrollments):
        """Transfers in and out of admissions the caller may already see (no other record)."""
        inbound_ids = [a.inbound_transfer_id for a in admissions if a.inbound_transfer_id]
        enrollment_ids = [e.id for e in enrollments]
        result = {"by_id": {}, "by_source": {}}
        if not inbound_ids and not enrollment_ids:
            return result
        origin = aliased(ProgrammeComponent)
        target = aliased(ProgrammeComponent)
        rows = (
            await self.db.execute(
                select(ComponentTransfer, origin.code, target.code)
                .join(origin, origin.id == ComponentTransfer.from_component_id)
                .join(target, target.id == ComponentTransfer.to_component_id)
                .where(
                    ComponentTransfer.id.in_(inbound_ids)
                    | ComponentTransfer.source_enrollment_id.in_(enrollment_ids)
                )
                .order_by(ComponentTransfer.transfer_date, ComponentTransfer.created_at)
            )
        ).all()
        for transfer, from_code, to_code in rows:
            view = OtpHistoryTransfer(
                transfer_id=transfer.id,
                transfer_date=transfer.transfer_date,
                status=transfer.status,
                from_component_code=from_code,
                to_component_code=to_code,
            )
            result["by_id"][transfer.id] = view
            if transfer.source_enrollment_id in enrollment_ids:
                result["by_source"].setdefault(transfer.source_enrollment_id, []).append(view)
        return result

    # Death in transit (Stage 16, decision register P16) --------------------------------------

    async def managed_by_transfer(self, enrollment_id):
        return (
            await self.db.scalar(
                select(ComponentTransfer.id)
                .where(
                    ComponentTransfer.source_enrollment_id == enrollment_id,
                    ComponentTransfer.status == "died_in_transit",
                )
                .limit(1)
            )
            is not None
        )

    async def record_death_in_transit(
        self, actor_user_id, row, died_on, cause_of_death, *, after_closure=False
    ):
        """Internal: the OTP exit "died" for a child who died on the way to the next site.

        Table 7.2 (2010 p.66) counts a death "during transit to SC" as an OTP death and 2016
        p.80 assigns it to the OTP report. The caller (the transfer workflow) holds the closure
        lock order and has already set the transfer status. The enrollment, ended on the
        transfer date, is moved to the date of death so that the exit date and the enrollment
        end still match. The ordinary exit endpoint keeps refusing ended enrollments.

        ``after_closure`` (Stage 17, P29): staff had closed the Episode manually after "not
        arrived". The Episode stays closed and the exit does not claim the closure; the close
        date moves only when the death is later than the closure, after the enrollment end.
        """
        admission, enrollment, episode, patient, _, location = row
        if await self._exit_for_admission(admission.id) is not None:
            raise otp_error("OTP_EXIT_ALREADY_EXISTS", "This OTP admission already has an exit.")
        category = await self._category("died")
        await self._validate_exit_date(died_on, admission, enrollment, patient.id, "died")
        record = OtpExitRecord(
            otp_admission_id=admission.id,
            exit_category_id=category.id,
            exit_category=category,
            exit_date=died_on,
            cause_of_death_as_recorded=cause_of_death,
            recorded_by_user_id=actor_user_id,
        )
        self.db.add(record)
        await self.db.flush()
        await self.cmam.correct_component_enrollment_end_date(enrollment.id, died_on, actor_user_id)
        if after_closure:
            if died_on > episode.closed_on:
                await self.cmam.correct_episode_close_date(episode.id, died_on, actor_user_id)
        elif not await self.cmam.has_active_enrollment(episode.id):
            await self.cmam.close_episode(episode.id, died_on, actor_user_id)
            record.episode_closed_by_exit = True
            await self.db.flush()
        await self.audit.record_event(
            EventCode.OTP_EXIT_RECORDED,
            actor_user_id=actor_user_id,
            resource_type="otp_exit_record",
            resource_id=record.id,
            location_id=location.id,
            details=self._audit_details(record, admission, patient, enrollment, episode),
        )
        return record

    async def correct_death_in_transit_date(
        self, actor_user_id, row, died_on, *, after_closure=False
    ):
        """Internal: move a death-in-transit exit, its enrollment end and, when the exit closed
        the Episode, the Episode close date (Stage 15 correction rules).

        ``after_closure`` (Stage 17, P29): the death was recorded after a manual closure. The
        close date then moves later to the date of death when needed, never earlier. Episodes
        closed by another workflow keep the Stage 15 refusal.
        """
        admission, enrollment, episode, patient, _, location = row
        record = await self._exit_for_admission(admission.id, lock=True)
        if record is None:
            raise otp_error("OTP_EXIT_NOT_FOUND", "OTP exit record not found.", 404)
        if died_on == record.exit_date:
            return record
        await self._validate_exit_date(died_on, admission, enrollment, patient.id, "died")
        if (
            not after_closure
            and episode.closed_on is not None
            and not record.episode_closed_by_exit
            and died_on > episode.closed_on
        ):
            raise otp_error(
                "OTP_EXIT_DATE_INVALID",
                "Exit date cannot fall after the closure of its CMAM Episode.",
                400,
            )
        record.exit_date = died_on
        await self.cmam.correct_component_enrollment_end_date(enrollment.id, died_on, actor_user_id)
        if record.episode_closed_by_exit or (after_closure and died_on > episode.closed_on):
            await self.cmam.correct_episode_close_date(episode.id, died_on, actor_user_id)
        record.updated_at = utc_now()
        await self.db.flush()
        await self.audit.record_event(
            EventCode.OTP_EXIT_CORRECTED,
            actor_user_id=actor_user_id,
            resource_type="otp_exit_record",
            resource_id=record.id,
            location_id=location.id,
            details=self._audit_details(
                record, admission, patient, enrollment, episode, ["exit_date"]
            ),
        )
        return record

    # Patient OTP history ---------------------------------------------------------------------

    async def history(self, actor, patient_id, pagination: PaginationParams):
        """Every OTP admission of the Patient the caller may read, newest first.

        Hidden admissions are neither listed nor counted. Exit details (and the derived
        days_since_previous_exit) appear only where the caller holds otp.exits.read. Nothing is
        compared with any rule value.
        """
        async with self.db.begin():
            user_id = actor.user.id
            patient_predicate = await visible_patient_predicate(self.access, user_id)
            visible = await self.db.scalar(
                select(Patient.id).where(Patient.id == patient_id, patient_predicate)
            )
            if visible is None:
                raise otp_error("PATIENT_NOT_FOUND", "Patient not found.", 404)
            location_predicate = await self.access.scope_filter(
                user_id, ADMISSIONS_READ, ComponentEnrollment.service_location_id
            )
            exit_scope = await self.access.scope_filter(
                user_id, READ, ComponentEnrollment.service_location_id, allow_empty=True
            )
            transfer_scope = await self.access.scope_filter(
                user_id,
                TRANSFERS_READ,
                ComponentEnrollment.service_location_id,
                allow_empty=True,
            )
            conditions = [CmamEpisode.patient_id == patient_id, location_predicate]
            base = (
                select(
                    OtpAdmission,
                    ComponentEnrollment,
                    CmamEpisode,
                    OtpExitRecord,
                    exit_scope.label("exit_visible"),
                    transfer_scope.label("transfers_visible"),
                )
                .join(
                    ComponentEnrollment,
                    ComponentEnrollment.id == OtpAdmission.component_enrollment_id,
                )
                .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                .outerjoin(OtpExitRecord, OtpExitRecord.otp_admission_id == OtpAdmission.id)
                .options(
                    joinedload(OtpAdmission.entry_category),
                    joinedload(OtpAdmission.entry_subtype),
                    joinedload(OtpExitRecord.exit_category),
                )
                .where(*conditions)
            )
            total = await self.db.scalar(
                select(func.count())
                .select_from(OtpAdmission)
                .join(
                    ComponentEnrollment,
                    ComponentEnrollment.id == OtpAdmission.component_enrollment_id,
                )
                .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                .where(*conditions)
            )
            # Exits the caller may see, for the plain date-difference fact.
            visible_exits = [
                (row.OtpAdmission.id, row.OtpExitRecord.exit_date)
                for row in (await self.db.execute(base)).all()
                if row.OtpExitRecord is not None and row.exit_visible
            ]
            rows = (
                await self.db.execute(
                    base.order_by(ComponentEnrollment.enrolled_on.desc(), OtpAdmission.id.desc())
                    .offset(pagination.offset)
                    .limit(pagination.page_size)
                )
            ).all()
            # Stage 17: exits the caller already sees show whether a death report is active.
            exit_ids = [row[3].id for row in rows if row[3] is not None and row.exit_visible]
            reported = set()
            if exit_ids:
                reported = set(
                    await self.db.scalars(
                        select(OtpExitFollowUpReport.otp_exit_record_id).where(
                            OtpExitFollowUpReport.otp_exit_record_id.in_(exit_ids),
                            OtpExitFollowUpReport.withdrawn_on.is_(None),
                        )
                    )
                )
            transfers = await self._history_transfers(
                [row[0] for row in rows if row.transfers_visible],
                [row[1] for row in rows if row.transfers_visible],
            )
            items = []
            for admission, enrollment, episode, record, exit_visible, transfers_visible in rows:
                earlier = [
                    exit_date
                    for owner, exit_date in visible_exits
                    if owner != admission.id and exit_date <= enrollment.enrolled_on
                ]
                items.append(
                    OtpAdmissionHistoryItem(
                        otp_admission_id=admission.id,
                        admission_date=enrollment.enrolled_on,
                        form_version=admission.form_version,
                        service_location_id=enrollment.service_location_id,
                        entry_category=choice(admission.entry_category),
                        entry_subtype=choice(admission.entry_subtype),
                        previous_otp_admission_id=admission.previous_otp_admission_id,
                        episode=OtpHistoryEpisode(
                            id=episode.id, status=episode.status, closed_on=episode.closed_on
                        ),
                        enrollment_status="ended" if enrollment.ended_on else "active",
                        exit_visible=bool(exit_visible),
                        exit=(
                            OtpHistoryExit(
                                exit_category=choice(record.exit_category),
                                exit_date=record.exit_date,
                                defaulter_confirmation=self.confirmation(record),
                                death_reported=record.id in reported,
                            )
                            if record is not None and exit_visible
                            else None
                        ),
                        days_since_previous_exit=(
                            (enrollment.enrolled_on - max(earlier)).days if earlier else None
                        ),
                        transfers_visible=bool(transfers_visible),
                        transfer_in=(
                            transfers["by_id"].get(admission.inbound_transfer_id)
                            if transfers_visible
                            else None
                        ),
                        transfers_out=(
                            transfers["by_source"].get(enrollment.id, [])
                            if transfers_visible
                            else []
                        ),
                    )
                )
            return OtpAdmissionHistoryPage(
                items=items, total=total, patient_id=patient_id, **pagination.model_dump()
            )
