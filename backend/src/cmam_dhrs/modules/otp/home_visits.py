"""OTP home visits and the follow-up list (Stage 17).

Sources: 2010 "Follow up activities" (p.29), Table 4.13 and "Home Visits" (p.45-46),
"Children who are Absentees and Defaulters" and "Missing Patients" (p.47-48). OTP staff request
a home follow-up; a volunteer or worker makes it and reports back; a user records the names and
what was reported (P26). Any OTP admission may have one, whatever its state (P25).

A home visit never ends an enrollment, records an exit, resolves a transfer or changes a visit
(P28). When the child is reported dead the response names, as a hint only, the record staff may
need to make next; nothing is performed or stored. Nothing here is compared with 2, 3, 7, 14 or
21, or with any rule value: every threshold in the follow-up list is chosen by the caller.
"""

from sqlalchemy import exists, func, select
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
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.otp.attendance import attendance_facts
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.exit_schemas import OtpListChild
from cmam_dhrs.modules.otp.home_visit_schemas import (
    OtpCaregiverContact,
    OtpFollowUpFilters,
    OtpFollowUpItem,
    OtpFollowUpPage,
    OtpHomeVisitCancel,
    OtpHomeVisitCorrection,
    OtpHomeVisitCreate,
    OtpHomeVisitDetail,
    OtpHomeVisitFilters,
    OtpHomeVisitHint,
    OtpHomeVisitListItem,
    OtpHomeVisitPage,
    OtpHomeVisitResult,
    OtpHomeVisitView,
)
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpExitFollowUpReport,
    OtpExitRecord,
    OtpFollowUpVisit,
    OtpHomeVisit,
    OtpHomeVisitAbsenceReason,
    OtpHomeVisitReason,
)
from cmam_dhrs.modules.otp.references import choice, resolve_reference
from cmam_dhrs.modules.otp.visits import READ as VISITS_READ
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.modules.patients.models import Caregiver, Patient, PatientCaregiver
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "otp.home_visits.read"
CREATE = "otp.home_visits.create"
CORRECT = "otp.home_visits.correct"
REASON_SET = "ng_home_visit_reason"
ABSENCE_REASON_SET = "ng_non_attendance_reason"
UNRESOLVED = ("pending", "not_arrived")
LINK_CLOSED_STATUSES = ("cancelled", "refused")
RESULT_TEXT = ("findings_as_recorded", "agreed_plan_as_recorded")
HINTS = {
    "RECORD_OTP_EXIT_DIED": (
        "The child was reported dead and the OTP enrollment is still active. If staff confirm "
        'it, record the OTP exit "died".'
    ),
    "RECORD_DEATH_IN_TRANSIT": (
        "The child was reported dead while a transfer from this admission is unresolved. If "
        "staff confirm it, record the death in transit on the transfer."
    ),
    "RECORD_DEATH_REPORT": (
        "The child was reported dead after a defaulter exit. If staff confirm it, record the "
        "death report on the exit."
    ),
}


def _error(code, message, status=400):
    return otp_error(code, message, status)


def _date_error(message):
    return _error("OTP_HOME_VISIT_DATE_INVALID", message)


def _child(patient):
    return OtpListChild(
        first_name=patient.first_name,
        middle_name=patient.middle_name,
        last_name=patient.last_name,
        sex=choice(patient.sex),
    )


class OtpHomeVisitService:
    """Admission-scoped home visits in the caller-owned request transaction."""

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)
        self.visits = OtpFollowUpVisitService(db, settings)
        self.admissions = self.visits.admissions

    # Loading -----------------------------------------------------------------------------------

    async def _visible_home_visit(self, user_id, home_visit_id, permission, *, lock=False):
        query = (
            self.admissions.record_query()
            .join(OtpHomeVisit, OtpHomeVisit.otp_admission_id == OtpAdmission.id)
            .add_columns(OtpHomeVisit)
            .where(OtpHomeVisit.id == home_visit_id, *await self.visits.scope(user_id, permission))
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(of=[OtpAdmission, OtpHomeVisit])
        row = (await self.db.execute(query)).first()
        if row is None:
            raise _error("OTP_HOME_VISIT_NOT_FOUND", "OTP home visit not found.", 404)
        return tuple(row[:6]), row[6]

    async def _reason_choices(self, link, visit_ids):
        rows = (
            await self.db.execute(
                select(link.home_visit_id, ReferenceValue)
                .join(ReferenceValue, ReferenceValue.id == link.reason_id)
                .where(link.home_visit_id.in_(visit_ids))
                .order_by(ReferenceValue.sort_order, ReferenceValue.code)
            )
        ).all()
        found = {}
        for visit_id, value in rows:
            found.setdefault(visit_id, []).append(choice(value))
        return found

    async def _views(self, visits):
        ids = [visit.id for visit in visits]
        reasons = await self._reason_choices(OtpHomeVisitReason, ids) if ids else {}
        absences = await self._reason_choices(OtpHomeVisitAbsenceReason, ids) if ids else {}
        return {
            visit.id: OtpHomeVisitView(
                id=visit.id,
                otp_admission_id=visit.otp_admission_id,
                status=visit.status,
                requested_on=visit.requested_on,
                reasons=reasons.get(visit.id, []),
                request_note_as_recorded=visit.request_note_as_recorded,
                assigned_to_name_as_recorded=visit.assigned_to_name_as_recorded,
                component_transfer_id=visit.component_transfer_id,
                otp_follow_up_visit_id=visit.otp_follow_up_visit_id,
                visited_on=visit.visited_on,
                visited_by_name_as_recorded=visit.visited_by_name_as_recorded,
                child_status=visit.child_status,
                findings_as_recorded=visit.findings_as_recorded,
                agreed_plan_as_recorded=visit.agreed_plan_as_recorded,
                absence_reasons=absences.get(visit.id, []),
                cancelled_on=visit.cancelled_on,
                cancellation_reason_as_recorded=visit.cancellation_reason_as_recorded,
                requested_by_user_id=visit.requested_by_user_id,
                closed_by_user_id=visit.closed_by_user_id,
                created_at=visit.created_at,
                updated_at=visit.updated_at,
            )
            for visit in visits
        }

    @staticmethod
    def _list_values(row):
        admission, _, _, patient, _, location = row
        return {
            "patient_id": patient.id,
            "child": _child(patient),
            "otp_registration_number": admission.otp_registration_number,
            "service_location": LocationView.model_validate(location),
        }

    async def _contact(self, patient_id):
        caregiver = await self.db.scalar(
            select(Caregiver)
            .join(PatientCaregiver, PatientCaregiver.caregiver_id == Caregiver.id)
            .where(
                PatientCaregiver.patient_id == patient_id,
                PatientCaregiver.ended_at.is_(None),
                PatientCaregiver.is_primary_contact.is_(True),
            )
        )
        if caregiver is None:
            return None
        return OtpCaregiverContact(
            first_name=caregiver.first_name,
            middle_name=caregiver.middle_name,
            last_name=caregiver.last_name,
            phone_number=caregiver.phone_number,
        )

    async def _hints(self, visit, row):
        """One hint from the current state when the child was reported dead; never stored."""
        if visit.child_status != "died":
            return []
        admission, enrollment, *_ = row
        if enrollment.ended_on is None:
            code = "RECORD_OTP_EXIT_DIED"
        elif await self._unresolved_transfer(enrollment.id):
            code = "RECORD_DEATH_IN_TRANSIT"
        elif await self._defaulter_without_report(admission.id):
            code = "RECORD_DEATH_REPORT"
        else:
            return []
        return [OtpHomeVisitHint(code=code, message=HINTS[code])]

    async def _unresolved_transfer(self, enrollment_id):
        parent = select(ComponentTransfer.id).where(
            ComponentTransfer.source_enrollment_id == enrollment_id
        )
        return await self.db.scalar(
            select(
                exists().where(
                    ComponentTransfer.status.in_(UNRESOLVED),
                    (ComponentTransfer.source_enrollment_id == enrollment_id)
                    | ComponentTransfer.parent_transfer_id.in_(parent),
                )
            )
        )

    async def _defaulter_without_report(self, admission_id):
        return await self.db.scalar(
            select(
                exists().where(
                    OtpExitRecord.otp_admission_id == admission_id,
                    OtpExitRecord.exit_category_id == ReferenceValue.id,
                    ReferenceValue.code == "defaulter",
                    ~select(OtpExitFollowUpReport.id)
                    .where(
                        OtpExitFollowUpReport.otp_exit_record_id == OtpExitRecord.id,
                        OtpExitFollowUpReport.withdrawn_on.is_(None),
                    )
                    .exists(),
                )
            )
        )

    async def _detail(self, row, visit):
        _, enrollment, _, patient, *_ = row
        refreshed = await self.db.get(OtpHomeVisit, visit.id, populate_existing=True)
        view = (await self._views([refreshed]))[refreshed.id]
        return OtpHomeVisitDetail(
            **view.model_dump(),
            **self._list_values(row),
            enrollment_status="ended" if enrollment.ended_on else "active",
            primary_caregiver=await self._contact(patient.id),
            hints=await self._hints(refreshed, row),
        )

    # Validation --------------------------------------------------------------------------------

    async def _values(self, codes, set_code, field):
        values = {}
        for code in codes or []:
            value = await resolve_reference(self.db, field, code, set_code)
            values[value.id] = value
        return values

    async def _check_links(self, admission, enrollment, transfer_id, visit_id):
        if transfer_id is not None:
            transfer = await self.db.get(ComponentTransfer, transfer_id)
            source = transfer.source_enrollment_id if transfer is not None else None
            if transfer is not None and source is None and transfer.parent_transfer_id:
                parent = await self.db.get(ComponentTransfer, transfer.parent_transfer_id)
                source = parent.source_enrollment_id
            if (
                transfer is None
                or source != enrollment.id
                or transfer.status in LINK_CLOSED_STATUSES
            ):
                raise _error(
                    "OTP_HOME_VISIT_LINK_INVALID",
                    "component_transfer_id must be a transfer of the child from this OTP "
                    "admission that was not cancelled or refused.",
                )
        if visit_id is not None:
            owner = await self.db.scalar(
                select(OtpFollowUpVisit.otp_admission_id).where(OtpFollowUpVisit.id == visit_id)
            )
            if owner != admission.id:
                raise _error(
                    "OTP_HOME_VISIT_LINK_INVALID",
                    "otp_follow_up_visit_id must be a follow-up visit of the same OTP admission.",
                )

    @staticmethod
    def _check_dates(final, enrollment):
        today = utc_now().date()
        requested_on = final["requested_on"]
        if requested_on < enrollment.enrolled_on or requested_on > today:
            raise _date_error(
                "requested_on cannot precede the OTP admission date or be in the future."
            )
        for field in ("visited_on", "cancelled_on"):
            value = final.get(field)
            if value is not None and (value < requested_on or value > today):
                raise _date_error(f"{field} cannot precede requested_on or be in the future.")

    @staticmethod
    def _check_absence_reasons(absence_values, child_status):
        if any(value.code == "death_of_child" for value in absence_values.values()) and (
            child_status != "died"
        ):
            raise _error(
                "OTP_HOME_VISIT_REASON_INVALID",
                "The non-attendance reason death_of_child requires child_status died.",
            )

    @staticmethod
    def _details(visit, admission, patient, enrollment, changed_fields=None):
        # Identifiers only: never the child's status, the visit status, reasons, dates, names,
        # caregiver details or free text. The event code does not reveal a death either.
        details = {
            "otp_home_visit_id": str(visit.id),
            "otp_admission_id": str(admission.id),
            "patient_id": str(patient.id),
            "component_enrollment_id": str(enrollment.id),
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(changed_fields)
        return details

    async def _record(self, code, actor, visit, row, changed_fields=None):
        admission, enrollment, _, patient, _, location = row
        await self.audit.record_event(
            code,
            actor_user_id=actor.user.id,
            resource_type="otp_home_visit",
            resource_id=visit.id,
            location_id=location.id,
            details=self._details(visit, admission, patient, enrollment, changed_fields),
        )

    async def _replace_links(self, link, visit_id, wanted):
        current = set(
            await self.db.scalars(select(link.reason_id).where(link.home_visit_id == visit_id))
        )
        if current == set(wanted):
            return False
        for item in await self.db.scalars(
            select(link).where(link.home_visit_id == visit_id, link.reason_id.not_in(wanted))
        ):
            await self.db.delete(item)
        for reason_id in set(wanted) - current:
            self.db.add(link(home_visit_id=visit_id, reason_id=reason_id))
        return True

    # Workflows ---------------------------------------------------------------------------------

    async def create(self, actor, admission_id, body: OtpHomeVisitCreate):
        """Request a home visit, or record one already made in one step (P25: any state)."""
        async with self.access.scoped_mutation(actor):
            user_id = actor.user.id
            row = await self.visits.visible_admission(user_id, admission_id, CREATE, lock=True)
            admission, enrollment, *_ = row
            await self.access.require(user_id, CREATE, row[5].id)
            completed = body.completed
            final = body.model_dump()
            self._check_dates(final, enrollment)
            await self._check_links(
                admission, enrollment, body.component_transfer_id, body.otp_follow_up_visit_id
            )
            reasons = await self._values(body.reason_codes, REASON_SET, "reason_codes")
            absences = await self._values(
                body.absence_reason_codes, ABSENCE_REASON_SET, "absence_reason_codes"
            )
            self._check_absence_reasons(absences, body.child_status)
            # The admission row lock serialises requests; the partial unique index backs it up.
            if not completed and await self._open_request(admission.id):
                raise self._already_requested()
            visit = OtpHomeVisit(
                otp_admission_id=admission.id,
                status="completed" if completed else "requested",
                requested_by_user_id=user_id,
                closed_by_user_id=user_id if completed else None,
                **body.model_dump(exclude={"reason_codes", "absence_reason_codes"}),
            )
            self.db.add(visit)
            try:
                await self.db.flush()
            except IntegrityError as exc:
                constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                if constraint not in (None, "uq_otp_home_visits_admission_requested"):
                    raise
                raise self._already_requested() from exc
            for reason_id in reasons:
                self.db.add(OtpHomeVisitReason(home_visit_id=visit.id, reason_id=reason_id))
            for reason_id in absences:
                self.db.add(OtpHomeVisitAbsenceReason(home_visit_id=visit.id, reason_id=reason_id))
            await self.db.flush()
            await self._record(EventCode.OTP_HOME_VISIT_RECORDED, actor, visit, row)
            return await self._detail(row, visit)

    async def _open_request(self, admission_id):
        return await self.db.scalar(
            select(
                exists().where(
                    OtpHomeVisit.otp_admission_id == admission_id,
                    OtpHomeVisit.status == "requested",
                )
            )
        )

    @staticmethod
    def _already_requested():
        return _error(
            "OTP_HOME_VISIT_ALREADY_REQUESTED",
            "This OTP admission already has a requested home visit; record its result or "
            "cancel it first.",
            409,
        )

    async def _requested(self, actor, home_visit_id):
        row, visit = await self._visible_home_visit(actor.user.id, home_visit_id, CREATE, lock=True)
        await self.access.require(actor.user.id, CREATE, row[5].id)
        if visit.status != "requested":
            raise _error(
                "OTP_HOME_VISIT_STATUS_INVALID",
                "Only a requested home visit can be completed or cancelled.",
                409,
            )
        return row, visit

    async def record_result(self, actor, home_visit_id, body: OtpHomeVisitResult):
        async with self.access.scoped_mutation(actor):
            row, visit = await self._requested(actor, home_visit_id)
            self._check_dates({"requested_on": visit.requested_on, **body.model_dump()}, row[1])
            absences = await self._values(
                body.absence_reason_codes, ABSENCE_REASON_SET, "absence_reason_codes"
            )
            self._check_absence_reasons(absences, body.child_status)
            for field, value in body.model_dump(exclude={"absence_reason_codes"}).items():
                setattr(visit, field, value)
            visit.status = "completed"
            visit.closed_by_user_id = actor.user.id
            visit.updated_at = utc_now()
            for reason_id in absences:
                self.db.add(OtpHomeVisitAbsenceReason(home_visit_id=visit.id, reason_id=reason_id))
            await self.db.flush()
            await self._record(EventCode.OTP_HOME_VISIT_UPDATED, actor, visit, row)
            return await self._detail(row, visit)

    async def cancel(self, actor, home_visit_id, body: OtpHomeVisitCancel):
        async with self.access.scoped_mutation(actor):
            row, visit = await self._requested(actor, home_visit_id)
            self._check_dates(
                {"requested_on": visit.requested_on, "cancelled_on": body.cancelled_on}, row[1]
            )
            visit.status = "cancelled"
            visit.cancelled_on = body.cancelled_on
            visit.cancellation_reason_as_recorded = body.cancellation_reason_as_recorded
            visit.closed_by_user_id = actor.user.id
            visit.updated_at = utc_now()
            await self.db.flush()
            await self._record(EventCode.OTP_HOME_VISIT_UPDATED, actor, visit, row)
            return await self._detail(row, visit)

    async def correct(self, actor, home_visit_id, body: OtpHomeVisitCorrection):
        async with self.access.scoped_mutation(actor):
            row, visit = await self._visible_home_visit(
                actor.user.id, home_visit_id, CORRECT, lock=True
            )
            admission, enrollment, *_ = row
            await self.access.require(actor.user.id, CORRECT, row[5].id)
            if visit.updated_at != body.expected_updated_at:
                raise _error(
                    "OTP_HOME_VISIT_VERSION_CONFLICT",
                    "The home visit changed after it was read. Reload it before correcting.",
                    409,
                )
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            reason_codes = changes.pop("reason_codes", None)
            absence_codes = changes.pop("absence_reason_codes", None)
            completed_only = {
                "visited_on",
                "visited_by_name_as_recorded",
                "child_status",
                *RESULT_TEXT,
            }
            cancelled_only = {"cancelled_on", "cancellation_reason_as_recorded"}
            required = {
                "visited_on",
                "visited_by_name_as_recorded",
                "child_status",
                *cancelled_only,
            }
            for field, value in changes.items():
                allowed = (
                    (field not in completed_only or visit.status == "completed")
                    and (field not in cancelled_only or visit.status == "cancelled")
                    and not (value is None and field in required)
                )
                if not allowed:
                    raise _error(
                        "OTP_HOME_VISIT_FIELD_NOT_ALLOWED",
                        f"{field} cannot be set to that state on a {visit.status} home visit.",
                    )
            if absence_codes is not None and visit.status != "completed":
                raise _error(
                    "OTP_HOME_VISIT_FIELD_NOT_ALLOWED",
                    "absence_reason_codes are recorded only on a completed home visit.",
                )
            final = {
                field: changes.get(field, getattr(visit, field))
                for field in ("requested_on", "visited_on", "cancelled_on", "child_status")
            }
            self._check_dates(final, enrollment)
            await self._check_links(
                admission,
                enrollment,
                changes.get("component_transfer_id", visit.component_transfer_id),
                changes.get("otp_follow_up_visit_id", visit.otp_follow_up_visit_id),
            )
            if absence_codes is not None:
                absences = await self._values(
                    absence_codes, ABSENCE_REASON_SET, "absence_reason_codes"
                )
            else:
                absences = {
                    value.id: value
                    for value in await self.db.scalars(
                        select(ReferenceValue)
                        .join(
                            OtpHomeVisitAbsenceReason,
                            OtpHomeVisitAbsenceReason.reason_id == ReferenceValue.id,
                        )
                        .where(OtpHomeVisitAbsenceReason.home_visit_id == visit.id)
                    )
                }
            self._check_absence_reasons(absences, final["child_status"])
            # A home visit cited by an active death report keeps child_status "died".
            if final["child_status"] != "died" and await self.db.scalar(
                select(
                    exists().where(
                        OtpExitFollowUpReport.otp_home_visit_id == visit.id,
                        OtpExitFollowUpReport.withdrawn_on.is_(None),
                    )
                )
            ):
                raise _error(
                    "OTP_HOME_VISIT_FIELD_NOT_ALLOWED",
                    "An active death report cites this home visit; withdraw or correct the "
                    "report before changing child_status.",
                    409,
                )
            changed = []
            if reason_codes is not None:
                reasons = await self._values(reason_codes, REASON_SET, "reason_codes")
                if await self._replace_links(OtpHomeVisitReason, visit.id, list(reasons)):
                    changed.append("reason_codes")
            if absence_codes is not None and await self._replace_links(
                OtpHomeVisitAbsenceReason, visit.id, list(absences)
            ):
                changed.append("absence_reason_codes")
            for field, value in changes.items():
                if getattr(visit, field) != value:
                    setattr(visit, field, value)
                    changed.append(field)
            if not changed:
                return await self._detail(row, visit)
            visit.updated_at = utc_now()
            await self.db.flush()
            await self._record(EventCode.OTP_HOME_VISIT_CORRECTED, actor, visit, row, changed)
            return await self._detail(row, visit)

    # Reading -----------------------------------------------------------------------------------

    async def detail(self, actor, home_visit_id):
        async with self.db.begin():
            row, visit = await self._visible_home_visit(actor.user.id, home_visit_id, READ)
            return await self._detail(row, visit)

    async def _page(self, conditions, pagination):
        base = (
            self.admissions.record_query()
            .join(OtpHomeVisit, OtpHomeVisit.otp_admission_id == OtpAdmission.id)
            .add_columns(OtpHomeVisit)
            .where(*conditions)
        )
        total = await self.db.scalar(
            select(func.count()).select_from(base.with_only_columns(OtpHomeVisit.id).subquery())
        )
        rows = (
            await self.db.execute(
                base.order_by(
                    OtpHomeVisit.requested_on.desc(),
                    OtpHomeVisit.created_at.desc(),
                    OtpHomeVisit.id.desc(),
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        ).all()
        views = await self._views([row[6] for row in rows])
        items = [
            OtpHomeVisitListItem(
                **views[row[6].id].model_dump(), **self._list_values(tuple(row[:6]))
            )
            for row in rows
        ]
        return OtpHomeVisitPage(items=items, total=total, **pagination.model_dump())

    async def for_admission(self, actor, admission_id, pagination: PaginationParams):
        async with self.db.begin():
            row = await self.visits.visible_admission(actor.user.id, admission_id, READ)
            return await self._page([OtpAdmission.id == row[0].id], pagination)

    async def list(self, actor, pagination: PaginationParams, filters: OtpHomeVisitFilters):
        async with self.db.begin():
            conditions = list(await self.visits.scope(actor.user.id, READ))
            if filters.status is not None:
                conditions.append(OtpHomeVisit.status == filters.status)
            if filters.service_location_id is not None:
                conditions.append(
                    ComponentEnrollment.service_location_id == filters.service_location_id
                )
            if filters.requested_from is not None:
                conditions.append(OtpHomeVisit.requested_on >= filters.requested_from)
            if filters.requested_to is not None:
                conditions.append(OtpHomeVisit.requested_on <= filters.requested_to)
            if filters.reason_code is not None:
                conditions.append(
                    select(OtpHomeVisitReason.id)
                    .join(ReferenceValue, ReferenceValue.id == OtpHomeVisitReason.reason_id)
                    .where(
                        OtpHomeVisitReason.home_visit_id == OtpHomeVisit.id,
                        ReferenceValue.code == filters.reason_code,
                    )
                    .exists()
                )
            return await self._page(conditions, pagination)

    # Follow-up list ----------------------------------------------------------------------------

    async def follow_up_list(
        self, actor, pagination: PaginationParams, filters: OtpFollowUpFilters
    ):
        """Children with an ACTIVE OTP enrollment in an open Episode, oldest attendance first.

        A child transferred out has an ended enrollment, whatever the transfer status, so is
        never listed here: transferred children are not absentees or defaulters. Missing
        patients come from GET /api/v1/transfers (status not_arrived or pending).
        """
        async with self.db.begin():
            user_id = actor.user.id
            patient_predicate, location_predicate, component = await self.visits.scope(
                user_id, VISITS_READ
            )
            home_visit_scope = await self.access.scope_filter(
                user_id,
                READ,
                ComponentEnrollment.service_location_id,
                allow_empty=filters.has_open_home_visit is None,
            )
            active = [ComponentEnrollment.ended_on.is_(None), location_predicate]
            if filters.service_location_id is not None:
                active.append(
                    ComponentEnrollment.service_location_id == filters.service_location_id
                )
            facts = attendance_facts(*active)
            open_visit = (
                select(OtpHomeVisit.id)
                .where(
                    OtpHomeVisit.otp_admission_id == OtpAdmission.id,
                    OtpHomeVisit.status == "requested",
                )
                .limit(1)
                .scalar_subquery()
            )
            conditions = [
                *active,
                CmamEpisode.closed_on.is_(None),
                patient_predicate,
                component,
            ]
            if filters.min_recorded_consecutive_absences is not None:
                conditions.append(
                    facts.c.recorded_consecutive_absences
                    >= filters.min_recorded_consecutive_absences
                )
            if filters.last_attended_before is not None:
                conditions.append(facts.c.last_attended_on < filters.last_attended_before)
            if filters.has_open_home_visit is not None:
                has_open = (
                    select(OtpHomeVisit.id)
                    .where(
                        OtpHomeVisit.otp_admission_id == OtpAdmission.id,
                        OtpHomeVisit.status == "requested",
                    )
                    .exists()
                )
                conditions += [
                    home_visit_scope,
                    has_open if filters.has_open_home_visit else ~has_open,
                ]

            def base(*columns):
                return (
                    select(*columns)
                    .select_from(OtpAdmission)
                    .join(
                        ComponentEnrollment,
                        ComponentEnrollment.id == OtpAdmission.component_enrollment_id,
                    )
                    .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
                    .join(Patient, Patient.id == CmamEpisode.patient_id)
                    .join(
                        ProgrammeComponent,
                        ProgrammeComponent.id == ComponentEnrollment.component_id,
                    )
                    .join(Location, Location.id == ComponentEnrollment.service_location_id)
                    .join(facts, facts.c.otp_admission_id == OtpAdmission.id)
                    .where(*conditions)
                )

            total = await self.db.scalar(base(func.count(OtpAdmission.id)))
            rows = (
                await self.db.execute(
                    base(
                        OtpAdmission,
                        ComponentEnrollment,
                        Patient,
                        Location,
                        facts.c.last_attended_on,
                        facts.c.recorded_consecutive_absences,
                        facts.c.last_recorded_absence_on,
                        home_visit_scope.label("home_visits_visible"),
                        open_visit.label("open_home_visit_id"),
                    )
                    .options(joinedload(Patient.sex))
                    .order_by(facts.c.last_attended_on, OtpAdmission.id)
                    .offset(pagination.offset)
                    .limit(pagination.page_size)
                )
            ).all()
            today = utc_now().date()
            items = [
                OtpFollowUpItem(
                    otp_admission_id=row.OtpAdmission.id,
                    patient_id=row.Patient.id,
                    child=_child(row.Patient),
                    otp_registration_number=row.OtpAdmission.otp_registration_number,
                    service_location=LocationView.model_validate(row.Location),
                    admission_date=row.ComponentEnrollment.enrolled_on,
                    last_attended_on=row.last_attended_on,
                    days_since_last_attended=(today - row.last_attended_on).days,
                    recorded_consecutive_absences=row.recorded_consecutive_absences,
                    last_recorded_absence_on=row.last_recorded_absence_on,
                    community_health_worker_name=row.OtpAdmission.community_health_worker_name,
                    home_visits_visible=bool(row.home_visits_visible),
                    open_home_visit_id=(
                        row.open_home_visit_id if row.home_visits_visible else None
                    ),
                )
                for row in rows
            ]
            return OtpFollowUpPage(items=items, total=total, **pagination.model_dump())
