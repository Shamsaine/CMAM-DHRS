"""The one counting function of the monthly CMAM report (Stage 20).

2010 Annex 9 (p.85 [PDF 76]) and Annex 10 (p.86-87 [77-78]); every cell is described in
docs/source_forms/NG-Monthly-Report-Annex9-Annex10-mapping.md. The report, the trend and the
lists of children all use ``enrollment_facts`` and ``lines_of`` below, for a start date, an end
date and a set of places, so that they can never disagree (decision register P64-P80).

Being in OTP is the ``outpatient_care`` ComponentEnrollment: ``service_location_id`` is the
site, ``enrolled_on`` the admission date and ``ended_on`` the exit or transfer date. Visit dates,
visit outcomes, the Episode status and the card ticks are never used. With

- A: enrolled_on < start and (ended_on is empty or ended_on >= start)
- D: start <= enrolled_on <= end
- G: start <= ended_on <= end
- H: enrolled_on <= end and (ended_on is empty or ended_on > end)

A + D - G = H holds for every enrollment, also one admitted and discharged on one day.

Nothing here writes, logs or audits anything.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from cmam_dhrs.modules.cmam.models import (
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ProgrammeComponent,
)
from cmam_dhrs.modules.otp.attendance import NOT_ATTENDED_OUTCOMES
from cmam_dhrs.modules.otp.forms import ENTRY_SUBTYPE_CATEGORY
from cmam_dhrs.modules.otp.models import (
    OtpAdmission,
    OtpAdmissionAssessment,
    OtpExitFollowUpReport,
    OtpExitRecord,
    OtpFollowUpVisit,
)
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceValue

OTP = "outpatient_care"
INPATIENT = "inpatient_care"
# A cancelled transfer restores the enrollment; a refused one changes nothing. Every other
# status (pending, not_arrived, arrived, died_in_transit) belongs to an ended enrollment.
NOT_COUNTING_TRANSFER = ("cancelled", "refused")
EXIT_LINES = {"recovered": "e1", "died": "e2", "defaulter": "e3", "non_recovered": "e4"}
DISCHARGE_LINES = ("e1", "e2", "e3", "e4")
# Lines a list of children can be opened for. HIV has none. "nc" not classified, "ux" an ended
# enrollment with neither an exit nor a counting transfer, "k1" a defaulter of an earlier month
# confirmed alive, "k2" a death reported later. Deaths use the neutral code "e2".
ENROLLMENT_LINES = (
    "a",
    "b1",
    "b2",
    "c",
    "nc",
    "d",
    "e1",
    "e2",
    "e3",
    "e4",
    "f",
    "g",
    "h",
    "ux",
)
CHANGE_LINES = ("k1", "k2")
LINES = ENROLLMENT_LINES + CHANGE_LINES
AGE_GROUPS = ("under_6", "from_6_to_23", "from_24_to_59", "from_60", "not_recorded")
REFERRAL_SOURCES = ("community", "self_referral", "from_other_centre", "from_inpatient")
SEXES = ("male", "female")


@dataclass(frozen=True)
class EnrollmentFact:
    """One OTP enrollment that touches the period, with what the report needs of it."""

    enrollment_id: UUID
    admission_id: UUID | None
    patient_id: UUID
    site_id: UUID
    enrolled_on: date
    ended_on: date | None
    category: str | None
    subtype: str | None
    age_months: int | None
    sex: str | None
    referral_source: str | None
    criterion_oedema: bool
    criterion_muac: bool
    criterion_wfh: bool
    exit_category: str | None
    transfer_to: str | None


def otp_component_id():
    return select(ProgrammeComponent.id).where(ProgrammeComponent.code == OTP).scalar_subquery()


def enrollment_facts_query(start: date, end: date, site_condition):
    """Every OTP enrollment at the places of ``site_condition`` in OTP at some time in
    [start, end]: one statement. A transfer is read through an aggregate, so that a refused, a
    cancelled and an active transfer on one enrollment never multiply its row."""
    category = aliased(ReferenceValue)
    subtype = aliased(ReferenceValue)
    sex = aliased(ReferenceValue)
    referral = aliased(ReferenceValue)
    exit_category = aliased(ReferenceValue)
    destination = aliased(ProgrammeComponent)
    transfer_to = (
        select(func.max(destination.code))
        .select_from(ComponentTransfer)
        .join(destination, destination.id == ComponentTransfer.to_component_id)
        .where(
            ComponentTransfer.source_enrollment_id == ComponentEnrollment.id,
            ComponentTransfer.status.not_in(NOT_COUNTING_TRANSFER),
        )
        .scalar_subquery()
    )
    return (
        select(
            ComponentEnrollment.id,
            OtpAdmission.id,
            CmamEpisode.patient_id,
            ComponentEnrollment.service_location_id,
            ComponentEnrollment.enrolled_on,
            ComponentEnrollment.ended_on,
            category.code,
            subtype.code,
            OtpAdmission.age_months,
            sex.code,
            referral.code,
            OtpAdmission.admission_criterion_oedema,
            OtpAdmission.admission_criterion_muac,
            OtpAdmission.admission_criterion_wfh,
            exit_category.code,
            transfer_to,
        )
        .select_from(ComponentEnrollment)
        .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
        .join(Patient, Patient.id == CmamEpisode.patient_id)
        .outerjoin(sex, sex.id == Patient.sex_reference_value_id)
        .outerjoin(OtpAdmission, OtpAdmission.component_enrollment_id == ComponentEnrollment.id)
        .outerjoin(category, category.id == OtpAdmission.entry_category_id)
        .outerjoin(subtype, subtype.id == OtpAdmission.entry_subtype_id)
        .outerjoin(referral, referral.id == OtpAdmission.referral_source_id)
        .outerjoin(OtpExitRecord, OtpExitRecord.otp_admission_id == OtpAdmission.id)
        .outerjoin(exit_category, exit_category.id == OtpExitRecord.exit_category_id)
        .where(
            ComponentEnrollment.component_id == otp_component_id(),
            site_condition,
            ComponentEnrollment.enrolled_on <= end,
            or_(ComponentEnrollment.ended_on.is_(None), ComponentEnrollment.ended_on >= start),
        )
    )


async def enrollment_facts(db, start: date, end: date, site_condition) -> list[EnrollmentFact]:
    rows = await db.execute(enrollment_facts_query(start, end, site_condition))
    return [
        EnrollmentFact(
            enrollment_id=row[0],
            admission_id=row[1],
            patient_id=row[2],
            site_id=row[3],
            enrolled_on=row[4],
            ended_on=row[5],
            category=row[6],
            subtype=row[7],
            age_months=row[8],
            sex=row[9],
            referral_source=row[10],
            criterion_oedema=bool(row[11]),
            criterion_muac=bool(row[12]),
            criterion_wfh=bool(row[13]),
            exit_category=row[14],
            transfer_to=row[15],
        )
        for row in rows
    ]


def category_of(fact: EnrollmentFact) -> str | None:
    """The recorded category, or the category of the recorded sub-type (Table 4.2)."""
    return fact.category or ENTRY_SUBTYPE_CATEGORY.get(fact.subtype or "")


def admission_line(fact: EnrollmentFact) -> str:
    """B1, B2, C or not classified (P66, P67). No age is calculated from a date of birth."""
    category = category_of(fact)
    if category == "old_case":
        return "c"
    if category == "new_case" and fact.age_months is not None:
        return "b1" if 6 <= fact.age_months <= 59 else "b2"
    return "nc"


def end_line(fact: EnrollmentFact) -> str:
    """E1-E4 from the exit (a death in transit has the exit "died": E2, never F), else F from a
    counting transfer, else unexplained."""
    if fact.exit_category is not None:
        return EXIT_LINES.get(fact.exit_category, "ux")
    if fact.transfer_to is not None:
        return "f"
    return "ux"


def lines_of(fact: EnrollmentFact, start: date, end: date) -> set[str]:
    """The report lines this enrollment is in for [start, end]."""
    found = set()
    if fact.enrolled_on < start and (fact.ended_on is None or fact.ended_on >= start):
        found.add("a")
    if start <= fact.enrolled_on <= end:
        found.update(("d", admission_line(fact)))
    if fact.ended_on is not None and start <= fact.ended_on <= end:
        found.update(("g", end_line(fact)))
    if fact.enrolled_on <= end and (fact.ended_on is None or fact.ended_on > end):
        found.add("h")
    return found


def is_new_case(fact: EnrollmentFact) -> bool:
    return category_of(fact) == "new_case"


def age_group(age: int | None) -> str:
    if age is None:
        return "not_recorded"
    if age < 6:
        return "under_6"
    if age <= 23:
        return "from_6_to_23"
    if age <= 59:
        return "from_24_to_59"
    return "from_60"


@dataclass(frozen=True)
class Counts:
    lines: Counter
    f_inpatient: int
    f_outpatient: int

    def __getitem__(self, line: str) -> int:
        return self.lines[line]

    @property
    def discharges(self) -> int:
        return sum(self.lines[line] for line in DISCHARGE_LINES)


def count(facts: Iterable[EnrollmentFact], start: date, end: date) -> Counts:
    lines: Counter = Counter({line: 0 for line in ENROLLMENT_LINES})
    f_inpatient = f_outpatient = 0
    for fact in facts:
        found = lines_of(fact, start, end)
        lines.update(found)
        if "f" in found:
            if fact.transfer_to == INPATIENT:
                f_inpatient += 1
            else:
                f_outpatient += 1
    return Counts(lines=lines, f_inpatient=f_inpatient, f_outpatient=f_outpatient)


def new_cases(facts: Iterable[EnrollmentFact], start: date, end: date) -> list[EnrollmentFact]:
    """Admissions in [start, end] whose category is "New case", with or without age."""
    return [f for f in facts if start <= f.enrolled_on <= end and is_new_case(f)]


def percentage(count_: int, denominator: int) -> str:
    """count / denominator as a percentage, rounded half up to one decimal, as a string."""
    value = Decimal(count_ * 100) / Decimal(denominator)
    return str(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def meets(count_: int, denominator: int, operator: str, value) -> bool:
    """The exact ratio compared with the target, never the rounded percentage (P71)."""
    left = Decimal(count_ * 100)
    right = Decimal(str(value)) * denominator
    return {">": left > right, ">=": left >= right, "<": left < right, "<=": left <= right}[
        operator
    ]


# Other statements of the report, each one statement over the same places. --------------


def _in_period(column, start, end):
    return and_(column >= start, column <= end)


def _enrollment_of_admission(query):
    return query.join(
        ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id
    ).where(ComponentEnrollment.component_id == otp_component_id())


def rutf_query(start: date, end: date, site_condition):
    """Sachets recorded as given (P73): visits by visit date plus exits by exit date, and the
    attended visits with no sachets recorded. One statement."""
    outcome = aliased(ReferenceValue)

    def visits(column):
        return _enrollment_of_admission(
            select(column)
            .select_from(OtpFollowUpVisit)
            .join(OtpAdmission, OtpAdmission.id == OtpFollowUpVisit.otp_admission_id)
            .outerjoin(outcome, outcome.id == OtpFollowUpVisit.visit_outcome_id)
        ).where(site_condition, _in_period(OtpFollowUpVisit.visit_date, start, end))

    given = visits(func.coalesce(func.sum(OtpFollowUpVisit.rutf_sachets_dispensed), 0))
    missing = visits(func.count(OtpFollowUpVisit.id)).where(
        OtpFollowUpVisit.rutf_sachets_dispensed.is_(None),
        or_(outcome.code.is_(None), outcome.code.not_in(NOT_ATTENDED_OUTCOMES)),
    )
    exits = _enrollment_of_admission(
        select(func.coalesce(func.sum(OtpExitRecord.discharge_rutf_sachets), 0))
        .select_from(OtpExitRecord)
        .join(OtpAdmission, OtpAdmission.id == OtpExitRecord.otp_admission_id)
    ).where(site_condition, _in_period(OtpExitRecord.exit_date, start, end))
    return select(given.scalar_subquery(), missing.scalar_subquery(), exits.scalar_subquery())


def hiv_query(start: date, end: date, site_condition):
    """HIV totals (P74): a child once per test date and result, by test date; and results
    without a test date for admissions of the period. One statement. Never logged."""
    result = aliased(ReferenceValue)
    tests = _enrollment_of_admission(
        select(
            CmamEpisode.patient_id.label("patient_id"),
            OtpAdmissionAssessment.hiv_test_date.label("test_date"),
            result.code.label("result"),
        )
        .select_from(OtpAdmissionAssessment)
        .join(OtpAdmission, OtpAdmission.id == OtpAdmissionAssessment.otp_admission_id)
        .join(result, result.id == OtpAdmissionAssessment.hiv_test_result_id)
    )
    tests = (
        tests.join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
        .where(site_condition, _in_period(OtpAdmissionAssessment.hiv_test_date, start, end))
        .distinct()
        .subquery()
    )
    undated = _enrollment_of_admission(
        select(func.count(OtpAdmissionAssessment.id))
        .select_from(OtpAdmissionAssessment)
        .join(OtpAdmission, OtpAdmission.id == OtpAdmissionAssessment.otp_admission_id)
    ).where(
        site_condition,
        OtpAdmissionAssessment.hiv_test_result_id.is_not(None),
        OtpAdmissionAssessment.hiv_test_date.is_(None),
        _in_period(ComponentEnrollment.enrolled_on, start, end),
    )
    return select(
        func.count().filter(tests.c.result == "positive"),
        func.count().filter(tests.c.result == "negative"),
        func.count(),
        undated.scalar_subquery(),
    ).select_from(tests)


def change_query(line: str, start: date, end: date, site_condition, *columns):
    """Changes to earlier reports (P72). k1: defaulter exits of an earlier month confirmed
    alive in the period. k2: active death reports learned in the period. E3 never changes."""
    category = aliased(ReferenceValue)
    if line == "k1":
        query = (
            select(*columns)
            .select_from(OtpExitRecord)
            .join(category, category.id == OtpExitRecord.exit_category_id)
            .join(OtpAdmission, OtpAdmission.id == OtpExitRecord.otp_admission_id)
            .where(
                category.code == "defaulter",
                _in_period(OtpExitRecord.defaulter_confirmed_on, start, end),
                OtpExitRecord.exit_date < start,
            )
        )
    else:
        query = (
            select(*columns)
            .select_from(OtpExitFollowUpReport)
            .join(OtpExitRecord, OtpExitRecord.id == OtpExitFollowUpReport.otp_exit_record_id)
            .join(OtpAdmission, OtpAdmission.id == OtpExitRecord.otp_admission_id)
            .where(
                OtpExitFollowUpReport.withdrawn_on.is_(None),
                _in_period(OtpExitFollowUpReport.learned_on, start, end),
            )
        )
    return _enrollment_of_admission(query).where(site_condition)


def change_date_column(line: str):
    return (
        OtpExitRecord.defaulter_confirmed_on if line == "k1" else OtpExitFollowUpReport.learned_on
    )


def changes_query(start: date, end: date, site_condition):
    """Both change counts in one statement."""
    return select(
        change_query(
            "k1", start, end, site_condition, func.count(OtpExitRecord.id)
        ).scalar_subquery(),
        change_query(
            "k2", start, end, site_condition, func.count(OtpExitFollowUpReport.id)
        ).scalar_subquery(),
    )
