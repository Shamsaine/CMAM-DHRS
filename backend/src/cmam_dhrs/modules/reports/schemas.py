"""Response shapes of the monthly report, the trend and the lists (Stage 20).

Numbers only, except the list of children (P77). HIV totals exist only on the ``WithHiv`` view
(P74): without the permission the field is absent, never null. Percentages are strings rounded
half up to one decimal; the front end never adds up, divides or compares.
"""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

RateResult = Literal["met", "not_met"]
# What the report does not include, put into words by the front end.
NotIncluded = Literal[
    "inpatient_outcomes",
    "rutf_stock",
    "rutf_at_admission",
    "sites_functional",
    "reports_received",
    "hiv_totals",
]


class ReportBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlaceView(ReportBase):
    id: UUID
    name: str
    type: str
    code: str | None


class ReportPlace(ReportBase):
    """The chosen place with its LGA and State; ``place`` is null for all places."""

    place: PlaceView | None
    lga: PlaceView | None
    state: PlaceView | None


class Target(ReportBase):
    rule_key: str
    operator: Literal[">", ">=", "<", "<="]
    value: str
    unit: str | None
    status: str


class Rate(ReportBase):
    count: int
    denominator: int
    percentage: str
    target: Target | None
    result: RateResult | None


class Rates(ReportBase):
    """Each discharge divided by all discharges (E1+E2+E3+E4). Absent with no discharges."""

    recovered: Rate
    died: Rate
    defaulter: Rate
    non_recovered: Rate


class Totals(ReportBase):
    a: int
    b1: int
    b2: int
    c: int
    not_classified: int
    d: int
    e1: int
    e2: int
    e3: int
    e4: int
    discharges: int
    f: int
    f_inpatient: int
    f_outpatient: int
    g: int
    h: int
    unexplained_exits: int
    rates: Rates | None


class Row(ReportBase):
    place: PlaceView
    totals: Totals


class BySex(ReportBase):
    male: int
    female: int
    not_recorded: int
    total: int


class Rutf(ReportBase):
    sachets_given: int
    boxes_given: str | None
    sachets_per_box: int | None
    visits_without_sachets: int


class Changes(ReportBase):
    confirmed_alive: int
    death_reported: int


class HivTotals(ReportBase):
    tested: int
    positive: int
    negative: int
    no_test_date: int


class SendingDate(ReportBase):
    level: Literal["facility_to_lga", "lga_to_state", "state_to_federal"]
    day: int
    date: date


class RuleSet(ReportBase):
    code: str | None
    status: str | None


class MonthlyReport(ReportBase):
    place: ReportPlace
    month: str
    first_day: date
    last_day: date
    counted_to: date
    month_complete: bool
    calculated_at: datetime
    totals: Totals
    new_cases_by_sex: BySex
    relapses: int
    rutf: Rutf
    changes: Changes
    row_level: Literal["state", "lga", "site"]
    rows: list[Row]
    sites_with_records: int
    not_included: list[NotIncluded]
    sending_date: SendingDate | None
    rule_set: RuleSet


class MonthlyReportWithHiv(MonthlyReport):
    hiv: HivTotals


MonthlyReportResponse = MonthlyReportWithHiv | MonthlyReport


class TrendMonth(ReportBase):
    month: str
    first_day: date
    last_day: date
    month_complete: bool
    a: int
    new_cases: int
    old_cases: int
    not_classified: int
    d: int
    e1: int
    e2: int
    e3: int
    e4: int
    discharges: int
    f: int
    g: int
    h: int
    rates: Rates | None


class AgeGroups(ReportBase):
    under_6: int
    from_6_to_23: int
    from_24_to_59: int
    from_60: int
    not_recorded: int


class Criteria(ReportBase):
    """Admission criteria ticked on new cases; a child can have more than one."""

    oedema: int
    muac: int
    wfh: int
    none: int


class Referral(ReportBase):
    community: int
    self_referral: int
    from_other_centre: int
    from_inpatient: int
    not_recorded: int


class NewCases(ReportBase):
    total: int
    by_sex: BySex
    by_age_group: AgeGroups
    criteria: Criteria
    referral: Referral
    relapses: int


class TrendTargets(ReportBase):
    recovered: Target | None
    died: Target | None
    defaulter: Target | None


class Trend(ReportBase):
    place: ReportPlace
    month: str
    months: list[TrendMonth]
    new_cases: NewCases
    targets: TrendTargets
    calculated_at: datetime
    rule_set: RuleSet


class ChildLine(ReportBase):
    admission_id: UUID
    first_name: str
    middle_name: str | None
    last_name: str
    registration_number: str | None
    site: PlaceView
    date: date


class ChildPage(ReportBase):
    items: list[ChildLine]
    total: int
    page: int
    page_size: int
    line: str
    month: str
