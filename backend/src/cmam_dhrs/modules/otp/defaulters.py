"""Defaulter follow-up (Stage 17): death reports on defaulter exits and the defaulter list.

2010 Table 7.2 (p.66) keeps one category, "defaulter"; "all defaults could be potential deaths
so need to be followed up" (p.69). 2016 7.1 (p.80) separates "Defaulter-Confirmed" (known to be
alive) from "Defaulter-Unconfirmed", and reports an unconfirmed defaulter later found to have died
in the "change of category" section (7.5, p.83). Staff record both facts; the system never
changes the exit, the enrollment, the Episode or the Patient (P8, P23, P24).

An error is corrected (the exit PATCH may still change "defaulter" to "died"); later news is
reported here.
"""

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, joinedload

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment, ProgrammeComponent
from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.otp.attendance import last_attended_on
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.exit_schemas import (
    OtpDeathReportCorrection,
    OtpDeathReportCreate,
    OtpDeathReportWithdrawal,
    OtpDefaulterFilters,
    OtpDefaulterItem,
    OtpDefaulterPage,
    OtpHomeVisitBrief,
    OtpListChild,
)
from cmam_dhrs.modules.otp.exits import CORRECT, CREATE, READ, OtpExitService
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpExitFollowUpReport,
    OtpExitRecord,
    OtpHomeVisit,
)
from cmam_dhrs.modules.otp.references import choice
from cmam_dhrs.modules.otp.service import READ as ADMISSIONS_READ
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

HOME_VISITS_READ = "otp.home_visits.read"
# Components whose admission shows that the child reached care again after the exit.
LATER_CARE_COMPONENTS = ("outpatient_care", "supplementary_feeding")


def _report_error(message, status=409):
    return otp_error("OTP_EXIT_FOLLOW_UP_NOT_ALLOWED", message, status)


def _date_error(message):
    return otp_error("OTP_EXIT_FOLLOW_UP_DATE_INVALID", message, 400)


class OtpDefaulterService(OtpExitService):
    """Death reports (P24) and the defaulter list, in the caller-owned request transaction."""

    @staticmethod
    def _report_details(report, record, admission, patient):
        # Identifiers only: never a date of death, a cause, a reason, a name or free text. The
        # event code and resource type are neutral, so an audit reader cannot tell a death.
        # Corrections carry no changed field names either: "died_on" or "cause_of_death" would
        # reveal what the report is about.
        return {
            "otp_exit_follow_up_report_id": str(report.id),
            "otp_exit_record_id": str(record.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
        }

    async def _locked_exit(self, actor, exit_id, permission):
        """Exit within scope (404), the closure lock order taken first, then the exit row."""
        admission_id = await self._admission_id_of_exit(actor.user.id, exit_id, permission)
        row = await self._locked_admission(actor.user.id, admission_id, permission)
        await self.access.require(actor.user.id, permission, row[5].id)
        record = await self._exit_for_admission(admission_id, lock=True)
        return row, record

    async def _check_dates(self, record, admission, learned_on, died_on):
        today = utc_now().date()
        if learned_on > today or learned_on < record.exit_date:
            raise _date_error(
                "learned_on cannot be in the future or precede the exit date of the defaulter."
            )
        if died_on is None:
            return
        attended = await last_attended_on(self.db, admission.id)
        if died_on > learned_on or (attended is not None and died_on < attended):
            raise _date_error(
                "died_on cannot follow learned_on or precede the child's last recorded "
                "attendance. It may precede the exit date."
            )

    async def _check_home_visit(self, home_visit_id, admission):
        if home_visit_id is None:
            return
        visit = await self.db.get(OtpHomeVisit, home_visit_id, populate_existing=True)
        if (
            visit is None
            or visit.otp_admission_id != admission.id
            or visit.status != "completed"
            or visit.child_status != "died"
        ):
            raise otp_error(
                "OTP_EXIT_FOLLOW_UP_HOME_VISIT_INVALID",
                "otp_home_visit_id must be a completed home visit of the same OTP admission "
                "that found the child had died.",
                400,
            )

    async def _later_care_exists(self, patient, enrollment, exit_date):
        return await self.db.scalar(
            select(
                exists().where(
                    ComponentEnrollment.episode_id == CmamEpisode.id,
                    CmamEpisode.patient_id == patient.id,
                    ComponentEnrollment.component_id == ProgrammeComponent.id,
                    ProgrammeComponent.code.in_(LATER_CARE_COMPONENTS),
                    ComponentEnrollment.id != enrollment.id,
                    ComponentEnrollment.enrolled_on >= exit_date,
                )
            )
        )

    async def record_death_report(self, actor, exit_id, body: OtpDeathReportCreate):
        async with self.access.scoped_mutation(actor):
            row, record = await self._locked_exit(actor, exit_id, CREATE)
            admission, enrollment, _, patient, _, location = row
            if record.exit_category.code != "defaulter":
                raise _report_error("A death report is recorded only on a defaulter exit.")
            if record.defaulter_confirmed_on is not None:
                raise _report_error(
                    "This defaulter is recorded as confirmed alive (2016 p.80 describes the "
                    "change only for an unconfirmed defaulter). Correct the confirmation first."
                )
            if await self.active_report(record) is not None:
                raise otp_error(
                    "OTP_EXIT_FOLLOW_UP_EXISTS", "A death report is already recorded for this exit."
                )
            # A later admission means the child reached care again. Nothing about it is revealed.
            if await self._later_care_exists(patient, enrollment, record.exit_date):
                raise _report_error("A death report cannot be recorded for this exit.")
            await self._check_dates(record, admission, body.learned_on, body.died_on)
            await self._check_home_visit(body.otp_home_visit_id, admission)
            report = OtpExitFollowUpReport(
                otp_exit_record_id=record.id,
                recorded_by_user_id=actor.user.id,
                **body.model_dump(),
            )
            self.db.add(report)
            try:
                await self.db.flush()
            except IntegrityError as exc:
                raise otp_error(
                    "OTP_EXIT_FOLLOW_UP_EXISTS", "A death report is already recorded for this exit."
                ) from exc
            await self.audit.record_event(
                EventCode.OTP_EXIT_FOLLOW_UP_RECORDED,
                actor_user_id=actor.user.id,
                resource_type="otp_exit_follow_up_report",
                resource_id=report.id,
                location_id=location.id,
                details=self._report_details(report, record, admission, patient),
            )
            return await self._detail(admission.id, record)

    async def _active_or_404(self, record):
        report = await self.active_report(record, lock=True)
        if report is None:
            raise otp_error(
                "OTP_EXIT_FOLLOW_UP_NOT_FOUND", "No active death report for this exit.", 404
            )
        return report

    async def correct_death_report(self, actor, exit_id, body: OtpDeathReportCorrection):
        async with self.access.scoped_mutation(actor):
            row, record = await self._locked_exit(actor, exit_id, CORRECT)
            admission, _, _, patient, _, location = row
            report = await self._active_or_404(record)
            if report.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_EXIT_FOLLOW_UP_VERSION_CONFLICT",
                    "The death report changed after it was read. Reload it before correcting.",
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            await self._check_dates(
                record,
                admission,
                changes.get("learned_on", report.learned_on),
                changes.get("died_on", report.died_on),
            )
            if "otp_home_visit_id" in changes:
                await self._check_home_visit(changes["otp_home_visit_id"], admission)
            changed = [field for field, value in changes.items() if getattr(report, field) != value]
            if not changed:
                return await self._detail(admission.id, record)
            for field in changed:
                setattr(report, field, changes[field])
            report.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_EXIT_FOLLOW_UP_CORRECTED,
                actor_user_id=actor.user.id,
                resource_type="otp_exit_follow_up_report",
                resource_id=report.id,
                location_id=location.id,
                details=self._report_details(report, record, admission, patient),
            )
            return await self._detail(admission.id, record)

    async def withdraw_death_report(self, actor, exit_id, body: OtpDeathReportWithdrawal):
        async with self.access.scoped_mutation(actor):
            row, record = await self._locked_exit(actor, exit_id, CORRECT)
            admission, _, _, patient, _, location = row
            report = await self._active_or_404(record)
            if report.updated_at != body.expected_updated_at:
                raise otp_error(
                    "OTP_EXIT_FOLLOW_UP_VERSION_CONFLICT",
                    "The death report changed after it was read. Reload it before withdrawing.",
                )
            if body.withdrawn_on > utc_now().date() or body.withdrawn_on < report.learned_on:
                raise _date_error("withdrawn_on cannot be in the future or precede learned_on.")
            report.withdrawn_on = body.withdrawn_on
            report.withdrawal_reason_as_recorded = body.withdrawal_reason_as_recorded
            report.withdrawn_by_user_id = actor.user.id
            report.updated_at = utc_now()
            await self.db.flush()
            await self.audit.record_event(
                EventCode.OTP_EXIT_FOLLOW_UP_WITHDRAWN,
                actor_user_id=actor.user.id,
                resource_type="otp_exit_follow_up_report",
                resource_id=report.id,
                location_id=location.id,
                details=self._report_details(report, record, admission, patient),
            )
            return await self._detail(admission.id, record)

    # Defaulter list ----------------------------------------------------------------------------

    async def defaulters(self, actor, pagination: PaginationParams, filters: OtpDefaulterFilters):
        """Defaulter exits the caller may read, scoped before counting; facts only."""
        async with self.db.begin():
            user_id = actor.user.id
            patient_predicate = await visible_patient_predicate(self.access, user_id)
            location_predicate = await self.access.scope_filter(
                user_id, READ, ComponentEnrollment.service_location_id
            )
            home_visit_scope = await self.access.scope_filter(
                user_id,
                HOME_VISITS_READ,
                ComponentEnrollment.service_location_id,
                allow_empty=True,
            )
            category = aliased(ReferenceValue)
            reported = (
                select(OtpExitFollowUpReport.id)
                .where(
                    OtpExitFollowUpReport.otp_exit_record_id == OtpExitRecord.id,
                    OtpExitFollowUpReport.withdrawn_on.is_(None),
                )
                .exists()
            )
            conditions = [
                category.code == "defaulter",
                patient_predicate,
                location_predicate,
            ]
            if filters.service_location_id is not None:
                conditions.append(
                    ComponentEnrollment.service_location_id == filters.service_location_id
                )
            if filters.exit_date_from is not None:
                conditions.append(OtpExitRecord.exit_date >= filters.exit_date_from)
            if filters.exit_date_to is not None:
                conditions.append(OtpExitRecord.exit_date <= filters.exit_date_to)
            if filters.confirmation == "confirmed":
                conditions.append(OtpExitRecord.defaulter_confirmed_on.is_not(None))
            elif filters.confirmation == "unconfirmed":
                conditions.append(OtpExitRecord.defaulter_confirmed_on.is_(None))
            if filters.death_reported is not None:
                conditions.append(reported if filters.death_reported else ~reported)

            def base(*columns):
                return (
                    select(*columns)
                    .select_from(OtpExitRecord)
                    .join(category, category.id == OtpExitRecord.exit_category_id)
                    .join(OtpAdmission, OtpAdmission.id == OtpExitRecord.otp_admission_id)
                    .join(
                        ComponentEnrollment,
                        ComponentEnrollment.id == OtpAdmission.component_enrollment_id,
                    )
                    .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                    .join(Patient, Patient.id == CmamEpisode.patient_id)
                    .join(Location, Location.id == ComponentEnrollment.service_location_id)
                    .where(*conditions)
                )

            total = await self.db.scalar(base(func.count(OtpExitRecord.id)))
            latest_visit = (
                select(OtpHomeVisit.id)
                .where(OtpHomeVisit.otp_admission_id == OtpAdmission.id)
                .order_by(
                    OtpHomeVisit.requested_on.desc(),
                    OtpHomeVisit.created_at.desc(),
                    OtpHomeVisit.id.desc(),
                )
                .limit(1)
                .scalar_subquery()
            )
            # Only a later admission the caller may read is named (no hint at hidden ones).
            returned = aliased(OtpAdmission)
            returned_enrollment = aliased(ComponentEnrollment)
            returned_scope = await self.access.scope_filter(
                user_id,
                ADMISSIONS_READ,
                returned_enrollment.service_location_id,
                allow_empty=True,
            )
            returned_id = (
                select(returned.id)
                .join(
                    returned_enrollment,
                    returned_enrollment.id == returned.component_enrollment_id,
                )
                .where(returned.previous_otp_admission_id == OtpAdmission.id, returned_scope)
                .order_by(returned_enrollment.enrolled_on, returned.id)
                .limit(1)
                .scalar_subquery()
            )
            rows = (
                await self.db.execute(
                    base(
                        OtpExitRecord,
                        OtpAdmission,
                        Patient,
                        Location,
                        reported.label("death_reported"),
                        home_visit_scope.label("home_visits_visible"),
                        latest_visit.label("latest_home_visit_id"),
                        returned_id.label("returned_admission_id"),
                    )
                    .options(joinedload(Patient.sex))
                    .order_by(OtpExitRecord.exit_date.desc(), OtpExitRecord.id)
                    .offset(pagination.offset)
                    .limit(pagination.page_size)
                )
            ).all()
            visit_ids = [
                row.latest_home_visit_id
                for row in rows
                if row.home_visits_visible and row.latest_home_visit_id is not None
            ]
            visits = {}
            if visit_ids:
                visits = {
                    visit.id: visit
                    for visit in await self.db.scalars(
                        select(OtpHomeVisit).where(OtpHomeVisit.id.in_(visit_ids))
                    )
                }
            today = utc_now().date()
            items = []
            for row in rows:
                record, admission, patient, location = row[:4]
                visit = visits.get(row.latest_home_visit_id) if row.home_visits_visible else None
                items.append(
                    OtpDefaulterItem(
                        otp_exit_record_id=record.id,
                        otp_admission_id=admission.id,
                        patient_id=patient.id,
                        child=OtpListChild(
                            first_name=patient.first_name,
                            middle_name=patient.middle_name,
                            last_name=patient.last_name,
                            sex=choice(patient.sex),
                        ),
                        otp_registration_number=admission.otp_registration_number,
                        service_location=LocationView.model_validate(location),
                        exit_date=record.exit_date,
                        days_since_exit=(today - record.exit_date).days,
                        default_reason_as_recorded=record.default_reason_as_recorded,
                        defaulter_confirmation=(
                            "confirmed" if record.defaulter_confirmed_on else "unconfirmed"
                        ),
                        death_reported=bool(row.death_reported),
                        home_visits_visible=bool(row.home_visits_visible),
                        latest_home_visit=(
                            OtpHomeVisitBrief(
                                id=visit.id,
                                status=visit.status,
                                requested_on=visit.requested_on,
                                visited_on=visit.visited_on,
                            )
                            if visit is not None
                            else None
                        ),
                        returned_admission_id=row.returned_admission_id,
                    )
                )
            return OtpDefaulterPage(items=items, total=total, **pagination.model_dump())
