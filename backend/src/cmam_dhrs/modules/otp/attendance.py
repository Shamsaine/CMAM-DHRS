"""Attendance facts for one OTP admission, computed on read (Stage 17, decision register P21-P22).

Definitions (one query, shared by the attendance detail, the follow-up list and the date checks):

- A visit counts as attended unless its recorded outcome is ``absent``, ``defaulter`` or
  ``died``. A visit with no outcome counts as attended.
- ``last_attended_on`` is the latest of the admission date and the attended visit dates.
- ``recorded_consecutive_absences`` is the number of distinct dates after ``last_attended_on``
  with an ``absent`` or ``defaulter`` outcome. A date with both an attended visit and an absence
  counts as attended, so it is never after ``last_attended_on``.
- ``last_recorded_absence_on`` is the latest date with an ``absent`` or ``defaulter`` outcome.

Facts belong to one OTP admission: a transferred child starts again at the receiving site, and
days in transit are not absences. Nothing is stored, and nothing here is compared with a rule
value: the system never records an absence for a missed session, never marks a child absent,
defaulter or missing, and never creates an exit. A count of 0 does not mean that the child
attended; it means that no absence was recorded.
"""

from sqlalchemy import case, func, select

from cmam_dhrs.modules.cmam.models import ComponentEnrollment
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpFollowUpVisit
from cmam_dhrs.modules.reference_data.models import ReferenceValue

# Recorded visit outcomes (ng_otp_visit_outcome) that are not attendance.
ABSENCE_OUTCOMES = ("absent", "defaulter")
NOT_ATTENDED_OUTCOMES = (*ABSENCE_OUTCOMES, "died")


def _visit_kinds():
    """One row per visit: admission, date and whether it is an attendance or an absence."""
    return (
        select(
            OtpFollowUpVisit.otp_admission_id.label("otp_admission_id"),
            OtpFollowUpVisit.visit_date.label("visit_date"),
            case(
                (ReferenceValue.code.in_(ABSENCE_OUTCOMES), "absence"),
                (ReferenceValue.code == "died", "died"),
                else_="attended",
            ).label("kind"),
        )
        .outerjoin(ReferenceValue, ReferenceValue.id == OtpFollowUpVisit.visit_outcome_id)
        .subquery("visit_kinds")
    )


def attendance_facts(*conditions):
    """Subquery of attendance facts per OTP admission, restricted by ``conditions``.

    ``conditions`` apply to ``OtpAdmission`` and ``ComponentEnrollment`` so that callers scope
    and filter before the visits are aggregated. Columns: ``otp_admission_id``,
    ``last_attended_on``, ``recorded_consecutive_absences``, ``last_recorded_absence_on``.
    """
    kinds = _visit_kinds()
    last_attended = (
        select(
            OtpAdmission.id.label("otp_admission_id"),
            func.greatest(
                ComponentEnrollment.enrolled_on,
                func.max(kinds.c.visit_date).filter(kinds.c.kind == "attended"),
            ).label("last_attended_on"),
        )
        .join(ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id)
        .outerjoin(kinds, kinds.c.otp_admission_id == OtpAdmission.id)
        .where(*conditions)
        .group_by(OtpAdmission.id, ComponentEnrollment.enrolled_on)
        .subquery("last_attended")
    )
    absences = kinds.alias("absences")
    return (
        select(
            last_attended.c.otp_admission_id,
            last_attended.c.last_attended_on,
            func.count(func.distinct(absences.c.visit_date))
            .filter(
                absences.c.kind == "absence",
                absences.c.visit_date > last_attended.c.last_attended_on,
            )
            .label("recorded_consecutive_absences"),
            func.max(absences.c.visit_date)
            .filter(absences.c.kind == "absence")
            .label("last_recorded_absence_on"),
        )
        .outerjoin(absences, absences.c.otp_admission_id == last_attended.c.otp_admission_id)
        .group_by(last_attended.c.otp_admission_id, last_attended.c.last_attended_on)
        .subquery("attendance_facts")
    )


async def facts_for(db, admission_id):
    """The attendance facts of one OTP admission, as a mapping (or None)."""
    facts = attendance_facts(OtpAdmission.id == admission_id)
    return (await db.execute(select(facts))).mappings().first()


async def last_attended_on(db, admission_id):
    facts = await facts_for(db, admission_id)
    return facts["last_attended_on"] if facts is not None else None


async def latest_attended_visit_date(db, admission_id):
    """The latest visit date whose outcome is not absent or defaulter (P30, Stage 17 fix B).

    Used for the "died" exit date only: absences are not evidence that the child was alive.
    A visit with the outcome "died" or with no outcome still bounds the date of death.
    """
    return await db.scalar(
        select(func.max(OtpFollowUpVisit.visit_date))
        .outerjoin(ReferenceValue, ReferenceValue.id == OtpFollowUpVisit.visit_outcome_id)
        .where(
            OtpFollowUpVisit.otp_admission_id == admission_id,
            (ReferenceValue.code.is_(None)) | (ReferenceValue.code.not_in(ABSENCE_OUTCOMES)),
        )
    )
