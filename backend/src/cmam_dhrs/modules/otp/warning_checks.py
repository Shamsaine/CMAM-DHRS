"""Advisory guideline checks for one OTP admission: pure functions (Stage 18, P31-P46).

No database access. The service loads the data and the rule values of the set in force, builds
the measurement series with ``build_series`` and calls ``evaluate``. Every limit comes from a
rule value; if a value is missing or has an unexpected shape the affected check is reported as
"cannot be checked" (``no_rule_value``), never with a fallback constant. A blank is never read as
"no": checks that need it report ``missing_data``.

Measurement series (one shared definition):

- The admission card measurements are visit 1, dated the admission date. Then the attended
  visits (``attendance.NOT_ATTENDED_OUTCOMES`` are left out: recorded absences are not visits),
  one entry per date, in date order. On a date with both the admission card and a visit, each
  value comes from the admission card when it is set, otherwise from the visit. On a date with
  several visits, each value comes from the most recently created visit that has it.
- ``visit_number`` as written on the card is not used for counting; the position in the series
  is (admission = visit 1, as on Annex 6).
- Weight checks use the entries that have a weight; when an entry without a weight lies inside
  the weights used, the item says so (``weight_missing_between``).
- Weight-for-height at an entry uses its own height or the latest earlier height of this
  admission (height is measured once a month, Table 4.12), with the date of the height used.
- Age for the respiratory rate: whole months from the date of birth when it is recorded,
  otherwise the "Age (months)" written at admission plus whole months since admission.
- Weeks count from this OTP admission, also for a child transferred in (P39).

Nothing is written, ticked, requested or chosen here (P31, P41).
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from cmam_dhrs.modules.otp.attendance import NOT_ATTENDED_OUTCOMES
from cmam_dhrs.modules.otp.wfh import TABLE_KEYS, lookup

# Unit conversions and rounding steps: the only literals allowed besides 0 and 1.
GRAMS_PER_KG = 1000
DAYS_PER_WEEK = 7
MONTHS_PER_YEAR = 12
WEIGHT_PRECISION = Decimal("0.1")
GAIN_PRECISION = Decimal("0.1")
WFH_AGREEMENT = Decimal("0.05")

ACTIONS = (
    "refer_sc",
    "home_visit",
    "investigate",
    "admission_check",
    "discharge_check",
    "record_check",
    "information",
)
REASONS = ("missing_data", "not_visible", "no_rule_value")
NO_OEDEMA = "no_oedema"
WHO_Z_SCORE = "who_z_score"
# Recorded reference codes (not thresholds).
FAILED_APPETITE_CODES = ("poor", "refused")
SEVERE_DEHYDRATION = "severe"
NEW_CASE = "new_case"
RETURNED_DEFAULTER = "returned_defaulter"

# Rule keys.
HV_LOSS = "otp.home_visit.weight_loss_visits"
HV_STATIC = "otp.home_visit.static_weight_visits"
HV_AFTER_SC = "otp.home_visit.after_sc_weeks"
CARD_BELOW_ADMISSION = "otp.card.below_admission_weight_from_visit"
REFER_LOSS = "otp.refer_sc.weight_loss_visits"
REFER_STATIC = "otp.refer_sc.static_weight_visits"
WEEK_CHECK = "otp.refer_sc.week_check"
TEMP_ABOVE = "otp.refer_sc.temperature_above_c"
TEMP_BELOW = "otp.refer_sc.temperature_below_c"
AXILLARY_HIGH = "otp.complications.axillary_temperature_high_c"
AXILLARY_LOW = "otp.complications.axillary_temperature_low_c"
RESPIRATORY_RATE = "otp.complications.respiratory_rate_by_age"
GAIN_RANGE = "otp.progress.expected_weight_gain_range"
NO_PROGRESS_WEEKS = "otp.refer_sc.no_progress_weeks"
NON_RECOVERED_WEEKS = "otp.non_recovered.weeks"
DISCHARGE_MUAC = "otp.discharge.muac_above_mm"
DISCHARGE_VISITS = "otp.discharge.consecutive_visits"
ADMISSION_MUAC = "otp.admission.muac_mm"
ADMISSION_OEDEMA = "otp.admission.oedema_grades_eligible"
ADMISSION_WHZ = "otp.admission.whz"
TRIAGE_OEDEMA = "otp.triage.refer_sc.oedema_grade"
TRIAGE_AGE = "otp.triage.refer_sc.age_below_months"
TRIAGE_WEIGHT = "otp.triage.refer_sc.weight_below_kg_if_over_6_months"
SAM_MUAC = "classification.sam.muac_below_mm"
SAM_WHZ = "classification.sam.whz_below"
NORMAL_WHZ = "classification.normal.whz_above"
RATION = "otp.rutf.ration_by_weight"
RULE_KEYS = (
    HV_LOSS,
    HV_STATIC,
    HV_AFTER_SC,
    CARD_BELOW_ADMISSION,
    REFER_LOSS,
    REFER_STATIC,
    WEEK_CHECK,
    TEMP_ABOVE,
    TEMP_BELOW,
    AXILLARY_HIGH,
    AXILLARY_LOW,
    RESPIRATORY_RATE,
    GAIN_RANGE,
    NO_PROGRESS_WEEKS,
    NON_RECOVERED_WEEKS,
    DISCHARGE_MUAC,
    DISCHARGE_VISITS,
    ADMISSION_MUAC,
    ADMISSION_OEDEMA,
    ADMISSION_WHZ,
    TRIAGE_OEDEMA,
    TRIAGE_AGE,
    TRIAGE_WEIGHT,
    SAM_MUAC,
    SAM_WHZ,
    NORMAL_WHZ,
    RATION,
    *TABLE_KEYS.values(),
)

T413 = "2010 guideline, Table 4.13, p.45 [PDF 36]"
T414 = "2010 guideline, Table 4.14, p.46 [PDF 37]"
T32 = "2010 guideline, Table 3.2, p.33 [PDF 24]"
T41 = "2010 guideline, Table 4.1, p.36 [PDF 27]"
T416 = "2010 guideline, Table 4.16, p.48 [PDF 39]"
FIG33 = "2010 guideline, Figure 3.3, p.35 [PDF 26]"
ANNEX6 = "2010 guideline, Annex 6, p.82 [PDF 73]"
ANNEX7 = "2010 guideline, Annex 7, p.83 [PDF 74]; Vitamin A, p.39 [PDF 30]"
ANNEX14 = "2010 guideline, Annex 14, p.95-96 [PDF 86-87]"

NOTE = (
    "These are provisional checks of the recorded data against the national guideline "
    "(FMoH CMAM 2010). Staff decide what to do; nothing has been recorded, changed or requested. "
    "No warning does not mean that the child is well: some signs are not checked, and blank "
    "fields cannot be checked."
)
ENDED_NOTE = (
    "This OTP enrollment has ended. Ended care is not evaluated, so no checks were made. " + NOTE
)
WEEKS_NOTE = "Weeks are counted from this OTP admission, also for a child transferred in."
# Guideline criteria the card does not let the system check (fixed list).
NOT_COVERED = (
    {
        "criterion": "Absences (weekly appointments not respected)",
        "source": T413,
        "note": "Shown as plain facts on the attendance view; not evaluated (P44).",
    },
    {"criterion": "Eats less than 3/4 of the prescribed daily ration of RUTF", "source": T413},
    {"criterion": "Repeated vomiting", "source": T414},
    {"criterion": "Malaria with signs of severity", "source": T414},
    {"criterion": "Abscess or extended skin lesions (needing IM or IV treatment)", "source": T414},
    {"criterion": "Very weak, apathy, unconscious", "source": T414},
    {"criterion": "Convulsions or fits", "source": T414},
)


# Inputs ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RuleInput:
    """A rule value as the evaluation read returns it (duck-typed: any object with these)."""

    value_type: str
    value: object
    unit: str | None = None
    source_reference: str = ""


@dataclass(frozen=True)
class AdmissionCard:
    admission_date: date
    weight_kg: Decimal | None = None
    muac_mm: int | None = None
    oedema_code: str | None = None
    oedema_label: str | None = None
    height_cm: Decimal | None = None
    wfh_value: Decimal | None = None
    wfh_standard: str | None = None


@dataclass(frozen=True)
class VisitInput:
    visit_date: date
    created_order: int
    outcome_code: str | None = None
    weight_kg: Decimal | None = None
    muac_mm: int | None = None
    oedema_code: str | None = None
    oedema_label: str | None = None
    height_cm: Decimal | None = None
    wfh_value: Decimal | None = None
    wfh_standard: str | None = None
    weight_loss: bool | None = None
    no_weight_change: bool | None = None
    temperature_c: Decimal | None = None
    respiratory_rate: int | None = None
    dehydrated: bool | None = None
    palmar_pallor: bool | None = None
    rutf_test_code: str | None = None
    rutf_test_label: str | None = None


@dataclass(frozen=True)
class Entry:
    on: date
    position: int
    has_visit: bool
    weight_kg: Decimal | None = None
    muac_mm: int | None = None
    oedema_code: str | None = None
    oedema_label: str | None = None
    height_cm: Decimal | None = None
    wfh_value: Decimal | None = None
    wfh_standard: str | None = None
    weight_loss: bool | None = None
    no_weight_change: bool | None = None
    temperature_c: Decimal | None = None
    respiratory_rate: int | None = None
    dehydrated: bool | None = None
    palmar_pallor: bool | None = None
    rutf_test_code: str | None = None
    rutf_test_label: str | None = None


@dataclass(frozen=True)
class AssessmentInput:
    temperature_c: Decimal | None = None
    respiratory_rate: int | None = None
    respiration_band_code: str | None = None
    dehydration_code: str | None = None
    chest_indrawing: bool | None = None


@dataclass(frozen=True)
class Context:
    evaluated_on: date
    series: tuple
    sex: str | None = None
    date_of_birth: date | None = None
    age_months_at_admission: int | None = None
    criterion_muac: bool = False
    criterion_oedema: bool = False
    criterion_wfh: bool = False
    entry_category: str | None = None
    entry_subtype: str | None = None
    from_sc: bool | None = None
    assessment_visible: bool = False
    assessment: AssessmentInput | None = None
    treatments_visible: bool = False
    vitamin_a_dates: tuple = ()
    transfers_visible: bool = False
    refused_sc_dates: tuple = ()

    @property
    def admission(self) -> Entry:
        return self.series[0]

    @property
    def latest(self) -> Entry:
        return self.series[-1]

    @property
    def admission_date(self) -> date:
        return self.admission.on


# Outputs ---------------------------------------------------------------------------------------


@dataclass
class Item:
    code: str
    action: str
    message: str
    values: dict = field(default_factory=dict)
    rule_keys: tuple = ()
    source_reference: str = ""
    flags: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Unchecked:
    code: str
    reason: str


@dataclass
class Evaluation:
    facts: dict
    warnings: list
    cannot_be_checked: list
    checked_without_warning: list


class NoRule(Exception):
    """A rule value is missing or does not have the expected type or shape."""


# Series ----------------------------------------------------------------------------------------

SERIES_FIELDS = (
    "weight_kg",
    "muac_mm",
    "height_cm",
    "weight_loss",
    "no_weight_change",
    "temperature_c",
    "respiratory_rate",
    "dehydrated",
    "palmar_pallor",
)
# Pairs that belong together (a code and its label, a value and its standard).
SERIES_PAIRS = (
    ("oedema_code", "oedema_label"),
    ("wfh_value", "wfh_standard"),
    ("rutf_test_code", "rutf_test_label"),
)
CARD_FIELDS = ("weight_kg", "muac_mm", "height_cm")
CARD_PAIRS = (("oedema_code", "oedema_label"), ("wfh_value", "wfh_standard"))


def build_series(card: AdmissionCard, visits) -> tuple:
    """The measurement series (see the module docstring)."""
    attended = [visit for visit in visits if visit.outcome_code not in NOT_ATTENDED_OUTCOMES]
    by_date: dict = {}
    for visit in attended:
        by_date.setdefault(visit.visit_date, []).append(visit)
    dates = sorted({card.admission_date, *by_date})
    entries = []
    for position, on in enumerate(dates, start=1):
        newest_first = sorted(by_date.get(on, ()), key=lambda v: v.created_order, reverse=True)
        values = {}
        for name in SERIES_FIELDS:
            values[name] = next(
                (getattr(v, name) for v in newest_first if getattr(v, name) is not None), None
            )
        for first, second in SERIES_PAIRS:
            source = next((v for v in newest_first if getattr(v, first) is not None), None)
            values[first] = getattr(source, first) if source else None
            values[second] = getattr(source, second) if source else None
        if on == card.admission_date:
            for name in CARD_FIELDS:
                if getattr(card, name) is not None:
                    values[name] = getattr(card, name)
            for first, second in CARD_PAIRS:
                if getattr(card, first) is not None:
                    values[first], values[second] = getattr(card, first), getattr(card, second)
        entries.append(Entry(on=on, position=position, has_visit=bool(newest_first), **values))
    return tuple(entries)


# Rule access -----------------------------------------------------------------------------------


def _number(value):
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise NoRule
    try:
        return Decimal(value)
    except ArithmeticError as error:  # pragma: no cover - guarded by validate_rule_value
        raise NoRule from error


class Rules:
    """Typed access to the rule values; every failure raises NoRule."""

    def __init__(self, values):
        self.values = dict(values or {})

    def _get(self, key, value_type):
        rule = self.values.get(key)
        if rule is None or getattr(rule, "value_type", None) != value_type:
            raise NoRule(key)
        return rule

    def source(self, key):
        rule = self.values.get(key)
        return getattr(rule, "source_reference", "") if rule is not None else ""

    def integer(self, key):
        value = self._get(key, "integer").value
        if isinstance(value, bool) or not isinstance(value, int):
            raise NoRule(key)
        return value

    def days(self, key):
        rule = self._get(key, "duration")
        if isinstance(rule.value, bool) or not isinstance(rule.value, int):
            raise NoRule(key)
        if rule.unit == "weeks":
            return rule.value * DAYS_PER_WEEK
        if rule.unit == "days":
            return rule.value
        raise NoRule(key)

    def months(self, key):
        rule = self._get(key, "duration")
        if rule.unit == "months" and isinstance(rule.value, int):
            return rule.value
        if rule.unit == "years" and isinstance(rule.value, int):
            return rule.value * MONTHS_PER_YEAR
        raise NoRule(key)

    def comparison(self, key):
        value = self._get(key, "comparison").value
        if not isinstance(value, dict) or value.get("operator") not in OPERATORS:
            raise NoRule(key)
        return value["operator"], _number(value.get("value"))

    def range_min(self, key):
        value = self._get(key, "range").value
        if not isinstance(value, dict) or value.get("min") is None:
            raise NoRule(key)
        return _number(value["min"]), bool(value.get("min_inclusive"))

    def text(self, key):
        value = self._get(key, "text").value
        if not isinstance(value, str):
            raise NoRule(key)
        return value

    def table(self, key, columns):
        value = self._get(key, "table").value
        if not isinstance(value, dict) or list(value.get("columns") or ()) != list(columns):
            raise NoRule(key)
        return [dict(zip(columns, row, strict=True)) for row in value.get("rows") or ()]

    def wfh_tables(self):
        return {
            key: rule.value
            for key in TABLE_KEYS.values()
            if (rule := self.values.get(key)) is not None and rule.value_type == "table"
        }


OPERATORS = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "=": lambda a, b: a == b,
}


def meets(measured, comparison):
    """True or False, or None when the measurement is blank."""
    if measured is None:
        return None
    operator, limit = comparison
    return OPERATORS[operator](Decimal(measured), limit)


# Shared facts ----------------------------------------------------------------------------------


def has_oedema(entry):
    """True for a recorded grade, False for "No oedema", None for a blank (never read as no)."""
    if entry.oedema_code is None:
        return None
    return entry.oedema_code != NO_OEDEMA


def whole_months(start: date, end: date) -> int:
    months = (end.year - start.year) * MONTHS_PER_YEAR + end.month - start.month
    return months - (1 if end.day < start.day else 0)


def age_months_on(ctx: Context, on: date):
    """(age in whole months, source) or (None, None)."""
    if ctx.date_of_birth is not None:
        return whole_months(ctx.date_of_birth, on), "date_of_birth"
    if ctx.age_months_at_admission is not None:
        return (
            ctx.age_months_at_admission + whole_months(ctx.admission_date, on),
            "age_at_admission",
        )
    return None, None


def respiratory_limit(rules: Rules, age_months):
    """The 'above_per_minute' limit of the band containing the age, or None (no band)."""
    rows = rules.table(
        RESPIRATORY_RATE, ("age_from_months", "age_below_months", "above_per_minute")
    )
    for row in rows:
        low, high = row["age_from_months"], row["age_below_months"]
        if not isinstance(low, int) or not isinstance(row["above_per_minute"], int):
            raise NoRule(RESPIRATORY_RATE)
        if age_months >= low and (high is None or age_months < high):
            return row["above_per_minute"]
    return None


def height_for(ctx: Context, entry: Entry):
    """(height, date measured) from the entry or the latest earlier entry of this admission."""
    for earlier in reversed(ctx.series[: entry.position]):
        if earlier.height_cm is not None:
            return earlier.height_cm, earlier.on
    return None, None


def wfh_at(ctx: Context, rules: Rules, entry: Entry):
    height, height_on = height_for(ctx, entry)
    return lookup(rules.wfh_tables(), ctx.sex, height, entry.weight_kg), height_on


def _days(start: date, end: date) -> int:
    return (end - start).days


def _iso(value):
    return value.isoformat() if isinstance(value, date) else value


def _num(value):
    return None if value is None else str(value)


def weighed(ctx: Context):
    return [entry for entry in ctx.series if entry.weight_kg is not None]


def _window_flags(ctx: Context, start: date, end: date):
    window = [entry for entry in ctx.series if start <= entry.on <= end]
    return {
        "possible_oedema_loss": any(has_oedema(entry) for entry in window),
        "weight_missing_between": any(entry.weight_kg is None for entry in window),
        "latest_visit_without_weight": ctx.latest.weight_kg is None,
    }


def _weights(entries):
    return [{"date": _iso(e.on), "weight_kg": _num(e.weight_kg)} for e in entries]


def trailing_losses(entries) -> int:
    count = 0
    for later, earlier in zip(reversed(entries), list(reversed(entries))[1:], strict=False):
        if later.weight_kg < earlier.weight_kg:
            count += 1
        else:
            break
    return count


def trailing_static(entries) -> int:
    if not entries:
        return 0
    latest = entries[-1].weight_kg
    count = 0
    for entry in reversed(entries):
        if entry.weight_kg == latest:
            count += 1
        else:
            break
    return count


# Collector -------------------------------------------------------------------------------------


class Collector:
    def __init__(self):
        self.warnings: list[Item] = []
        self.cannot: list[Unchecked] = []
        self.ok: list[str] = []

    def warn(self, item):
        self.warnings.append(item)

    def unchecked(self, code, reason):
        self.cannot.append(Unchecked(code, reason))

    def passed(self, code):
        self.ok.append(code)


# Progress checks -------------------------------------------------------------------------------


def _loss_or_static(ctx, rules, out, *, kind):
    refer_code, refer_key, hv_code, hv_key, count_of = (
        ("WEIGHT_LOSS_REFER", REFER_LOSS, "WEIGHT_LOSS_HOME_VISIT", HV_LOSS, trailing_losses)
        if kind == "loss"
        else (
            "STATIC_WEIGHT_REFER",
            REFER_STATIC,
            "STATIC_WEIGHT_HOME_VISIT",
            HV_STATIC,
            trailing_static,
        )
    )
    entries = weighed(ctx)
    limits = {}
    for code, key in ((refer_code, refer_key), (hv_code, hv_key)):
        try:
            limits[code] = rules.integer(key)
        except NoRule:
            out.unchecked(code, "no_rule_value")
    if not limits:
        return
    if len(entries) <= 1:
        for code in limits:
            out.unchecked(code, "missing_data")
        return
    count = count_of(entries)
    used = entries[-(count + 1) :] if kind == "loss" else entries[-count:]
    refer = refer_code in limits and count >= limits[refer_code]
    for code, key, action, table, source in (
        (refer_code, refer_key, "refer_sc", "Table 4.14, p.46", T414),
        (hv_code, hv_key, "home_visit", "Table 4.13, p.45", T413),
    ):
        if code not in limits:
            continue
        if count >= limits[code] and not (code == hv_code and refer):
            listed = (
                "for referral to stabilisation care"
                if action == "refer_sc"
                else ("for a home visit")
            )
            what = (
                f"Weight lower at {count} visits in a row"
                if kind == "loss"
                else f"The same weight at {count} visits in a row"
            )
            flags = _window_flags(ctx, used[0].on, used[-1].on)
            if kind != "loss":
                flags.pop("possible_oedema_loss")
            out.warn(
                Item(
                    code=code,
                    action=action,
                    message=f"{what}. The guideline ({table}) lists this {listed}.",
                    values={"count": count, "limit": limits[code], "weights": _weights(used)},
                    rule_keys=(key,),
                    source_reference=rules.source(key) or source,
                    flags=flags,
                )
            )
        else:
            out.passed(code)


def check_below_admission(ctx, rules, out):
    code = "BELOW_ADMISSION_WEIGHT"
    try:
        from_visit = rules.integer(CARD_BELOW_ADMISSION)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    later = [e for e in weighed(ctx) if e.on > ctx.admission_date]
    if ctx.admission.weight_kg is None or not later:
        return out.unchecked(code, "missing_data")
    latest = later[-1]
    if latest.position < from_visit or latest.weight_kg >= ctx.admission.weight_kg:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="home_visit",
            message=(
                f"Weight at visit {latest.position} is below the admission weight. The OTP card "
                "(Annex 6, p.82, mark *) says: if below admission weight arrange home visit or "
                "refer to inpatient care."
            ),
            values={
                "admission_weight_kg": _num(ctx.admission.weight_kg),
                "latest_weight_kg": _num(latest.weight_kg),
                "latest_weight_on": _iso(latest.on),
                "visit_position": latest.position,
                "from_visit": from_visit,
            },
            rule_keys=(CARD_BELOW_ADMISSION,),
            source_reference=rules.source(CARD_BELOW_ADMISSION) or ANNEX6,
            flags=_window_flags(ctx, ctx.admission_date, latest.on),
        )
    )


def check_week3_below_admission(ctx, rules, out):
    code = "WEEK3_BELOW_ADMISSION_WEIGHT"
    try:
        week_days = rules.days(WEEK_CHECK)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    if not (ctx.criterion_muac or ctx.criterion_wfh):
        return out.passed(code)
    later = [e for e in weighed(ctx) if e.on > ctx.admission_date]
    if not later:
        return out.unchecked(code, "missing_data")
    latest = later[-1]
    if _days(ctx.admission_date, latest.on) < week_days:
        return out.passed(code)
    if ctx.admission.weight_kg is None:
        return out.unchecked(code, "missing_data")
    if latest.weight_kg >= ctx.admission.weight_kg:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="refer_sc",
            message=(
                "Admitted on MUAC or weight-for-height, and the weight recorded "
                f"{_days(ctx.admission_date, latest.on)} days after admission is lower than the "
                'admission weight. The guideline (Table 4.14, p.46) lists "weight at week 3 lower '
                'than weight at admission" for referral to stabilisation care. ' + WEEKS_NOTE
            ),
            values={
                "admission_weight_kg": _num(ctx.admission.weight_kg),
                "latest_weight_kg": _num(latest.weight_kg),
                "latest_weight_on": _iso(latest.on),
                "days_since_admission": _days(ctx.admission_date, latest.on),
                "from_days": week_days,
            },
            rule_keys=(WEEK_CHECK,),
            source_reference=rules.source(WEEK_CHECK) or T414,
            flags=_window_flags(ctx, ctx.admission_date, latest.on),
        )
    )


def check_oedema_onset(ctx, rules, out):
    code = "OEDEMA_ONSET"
    latest = ctx.latest
    now = has_oedema(latest)
    if latest.position == 1 or now is None:
        return out.unchecked(code, "missing_data")
    if not now:
        return out.passed(code)
    earlier = [has_oedema(e) for e in ctx.series[:-1]]
    if False in earlier:
        absent_on = next(e.on for e in ctx.series[:-1] if has_oedema(e) is False)
        return out.warn(
            Item(
                code=code,
                action="refer_sc",
                message=(
                    f"Oedema {latest.oedema_label} recorded on {latest.on.isoformat()} after "
                    f'"No oedema" was recorded on {absent_on.isoformat()}. The guideline (Table '
                    '4.14, p.46) lists "Onset of oedema when previously absent" for referral to '
                    "stabilisation care."
                ),
                values={
                    "oedema": latest.oedema_label,
                    "on": _iso(latest.on),
                    "absent_on": _iso(absent_on),
                },
                source_reference=T414,
            )
        )
    if all(value is None for value in earlier):
        return out.unchecked(code, "missing_data")
    out.passed(code)


def check_oedema_week3(ctx, rules, out):
    code = "OEDEMA_WEEK3"
    try:
        week_days = rules.days(WEEK_CHECK)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    at_admission = has_oedema(ctx.admission)
    if at_admission is None:
        return out.unchecked(code, "missing_data")
    if not at_admission or _days(ctx.admission_date, ctx.latest.on) < week_days:
        return out.passed(code)
    now = has_oedema(ctx.latest)
    if now is None:
        return out.unchecked(code, "missing_data")
    if not now:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="refer_sc",
            message=(
                f"Oedema {ctx.latest.oedema_label} is still recorded "
                f"{_days(ctx.admission_date, ctx.latest.on)} days after admission. The guideline "
                '(Table 4.14, p.46) lists "Oedema is not disappearing at week 3" for referral to '
                "stabilisation care. " + WEEKS_NOTE
            ),
            values={
                "admission_oedema": ctx.admission.oedema_label,
                "latest_oedema": ctx.latest.oedema_label,
                "latest_on": _iso(ctx.latest.on),
                "days_since_admission": _days(ctx.admission_date, ctx.latest.on),
                "from_days": week_days,
            },
            rule_keys=(WEEK_CHECK,),
            source_reference=rules.source(WEEK_CHECK) or T414,
        )
    )


def latest_gain(ctx):
    """(gain in g per kg of the earlier weight per week, earlier entry, later entry) or None."""
    entries = weighed(ctx)
    if len(entries) <= 1:
        return None
    *_, earlier, later = entries
    days = _days(earlier.on, later.on)
    if earlier.weight_kg == 0 or days == 0:
        return None
    grams = (later.weight_kg - earlier.weight_kg) * GRAMS_PER_KG
    return grams / earlier.weight_kg / days * DAYS_PER_WEEK, earlier, later


def check_low_weight_gain(ctx, rules, out):
    code = "LOW_WEIGHT_GAIN"
    try:
        minimum, inclusive = rules.range_min(GAIN_RANGE)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    found = latest_gain(ctx)
    if found is None:
        return out.unchecked(code, "missing_data")
    gain, earlier, later = found
    if gain > minimum or (inclusive and gain == minimum):
        return out.passed(code)
    flags = _window_flags(ctx, earlier.on, later.on)
    action = "information" if flags["possible_oedema_loss"] else "investigate"
    expected = earlier.weight_kg * minimum / GRAMS_PER_KG
    out.warn(
        Item(
            code=code,
            action=action,
            message=(
                f"Weight gain between {earlier.on.isoformat()} and {later.on.isoformat()} was "
                f"{gain.quantize(GAIN_PRECISION, rounding=ROUND_HALF_UP)} g per kg per week, "
                f"below {minimum} g per kg per week. The guideline (Table 4.12 footnote, p.44) "
                "says that if the gain is less than this, the reason should be investigated "
                "(e.g. sharing of RUTF or underlying illness)."
            ),
            values={
                "gain_g_per_kg_per_week": str(
                    gain.quantize(GAIN_PRECISION, rounding=ROUND_HALF_UP)
                ),
                "minimum_g_per_kg_per_week": str(minimum),
                "minimum_weekly_gain_kg_for_earlier_weight": str(expected),
                "weights": _weights((earlier, later)),
            },
            rule_keys=(GAIN_RANGE,),
            source_reference=rules.source(GAIN_RANGE),
            flags=flags,
        )
    )


def check_from_sc(ctx, rules, out):
    code = "FROM_SC_FIRST_WEEK"
    try:
        after_days = rules.days(HV_AFTER_SC)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    if ctx.from_sc is None:
        return out.unchecked(code, "missing_data")
    days = _days(ctx.admission_date, ctx.evaluated_on)
    if not ctx.from_sc or days >= after_days:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="home_visit",
            message=(
                f"Admitted from stabilisation care {days} days ago. The guideline (Table 4.13, "
                'p.45) lists "All transferred from Stabilisation care (during first week)" for a '
                "home visit."
            ),
            values={"days_since_admission": days, "within_days": after_days},
            rule_keys=(HV_AFTER_SC,),
            source_reference=rules.source(HV_AFTER_SC) or T413,
        )
    )


def check_refused_sc(ctx, rules, out):
    code = "REFUSED_SC"
    if not ctx.transfers_visible:
        return out.unchecked(code, "not_visible")
    if not ctx.refused_sc_dates:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="home_visit",
            message=(
                "A refusal of transfer to stabilisation care is recorded for this admission. The "
                'guideline (Table 4.13, p.45) lists "Family refuses Stabilisation care despite '
                "health worker's advice\" for a home visit."
            ),
            values={"refused_on": [_iso(d) for d in sorted(ctx.refused_sc_dates)]},
            source_reference=T413,
        )
    )


def check_weeks(ctx, rules, out, discharge_all_met):
    for code, key, text in (
        (
            "FOUR_WEEKS",
            NO_PROGRESS_WEEKS,
            "The guideline says both that a child treated in OTP for 4 weeks who has not reached "
            "discharge criteria is transferred to stabilisation care for investigation (p.47) "
            "and that care should bring the child to discharge criteria in approximately 8 "
            "weeks (for marasmic cases; sooner with oedema, p.45). Shown for information only.",
        ),
        (
            "TWELVE_WEEKS",
            NON_RECOVERED_WEEKS,
            "The guideline gives 12 weeks in OTP without reaching discharge criteria (p.48; "
            'provisional, decision register D2), while Table 7.2 (p.66) says "after four months '
            'in treatment". Shown for information only; no exit category is suggested.',
        ),
    ):
        try:
            limit = rules.days(key)
        except NoRule:
            out.unchecked(code, "no_rule_value")
            continue
        days = _days(ctx.admission_date, ctx.evaluated_on)
        if days < limit or discharge_all_met:
            out.passed(code)
            continue
        out.warn(
            Item(
                code=code,
                action="information",
                message=(
                    f"{days // DAYS_PER_WEEK} full weeks in OTP and the measurable discharge "
                    f"criteria of Table 4.16 are not all shown as met. {text} {WEEKS_NOTE}"
                ),
                values={"days_since_admission": days, "from_days": limit},
                rule_keys=(key,),
                source_reference=rules.source(key),
            )
        )


# Latest attended visit -------------------------------------------------------------------------


def _latest_visit(ctx):
    return ctx.latest if ctx.latest.has_visit else None


def check_temperature(ctx, rules, out):
    code = "TEMPERATURE"
    try:
        above, below = rules.comparison(TEMP_ABOVE), rules.comparison(TEMP_BELOW)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    visit = _latest_visit(ctx)
    if visit is None or visit.temperature_c is None:
        return out.unchecked(code, "missing_data")
    high, low = meets(visit.temperature_c, above), meets(visit.temperature_c, below)
    if not (high or low):
        return out.passed(code)
    what = "Fever" if high else "Hypothermia"
    limit = above if high else below
    out.warn(
        Item(
            code=code,
            action="refer_sc",
            message=(
                f"Temperature {visit.temperature_c} °C on {visit.on.isoformat()}. The guideline "
                f"(Table 4.14, p.46) lists {what.lower()} {limit[0]} {limit[1]} °C for referral to "
                "stabilisation care. The card does not record where the temperature was taken."
            ),
            values={
                "temperature_c": _num(visit.temperature_c),
                "on": _iso(visit.on),
                "limit": f"{limit[0]} {limit[1]}",
            },
            rule_keys=(TEMP_ABOVE, TEMP_BELOW),
            source_reference=rules.source(TEMP_ABOVE if high else TEMP_BELOW),
        )
    )


def _fast_breathing(ctx, rules, on, rate):
    """(True/False, values) or (None, reason)."""
    try:
        age, source = age_months_on(ctx, on)
        if age is None:
            return None, "missing_data"
        limit = respiratory_limit(rules, age)
    except NoRule:
        return None, "no_rule_value"
    if limit is None:
        return None, "no_rule_value"
    if rate is None:
        return None, "missing_data"
    return rate > limit, {
        "rate_per_minute": rate,
        "above_per_minute": limit,
        "age_months": age,
        "age_from": source,
    }


def check_respiratory(ctx, rules, out):
    visit = _latest_visit(ctx)
    if visit is None:
        out.unchecked("RESPIRATORY_RATE", "missing_data")
        out.unchecked("PALLOR_WITH_FAST_BREATHING", "missing_data")
        return
    fast, detail = _fast_breathing(ctx, rules, visit.on, visit.respiratory_rate)
    if fast is None:
        out.unchecked("RESPIRATORY_RATE", detail)
        out.unchecked("PALLOR_WITH_FAST_BREATHING", detail)
        return
    if not fast:
        out.passed("RESPIRATORY_RATE")
        out.passed("PALLOR_WITH_FAST_BREATHING")
        return
    values = {**detail, "on": _iso(visit.on)}
    out.warn(
        Item(
            code="RESPIRATORY_RATE",
            action="refer_sc",
            message=(
                f"Respiratory rate {visit.respiratory_rate} per minute on {visit.on.isoformat()} "
                f"at {detail['age_months']} months, above {detail['above_per_minute']}. The "
                "guideline (Table 4.14, p.46) lists severe respiratory distress (IMCI criteria) "
                "for referral to stabilisation care."
            ),
            values=values,
            rule_keys=(RESPIRATORY_RATE,),
            source_reference=rules.source(RESPIRATORY_RATE),
        )
    )
    if visit.palmar_pallor is None:
        return out.unchecked("PALLOR_WITH_FAST_BREATHING", "missing_data")
    if not visit.palmar_pallor:
        return out.passed("PALLOR_WITH_FAST_BREATHING")
    out.warn(
        Item(
            code="PALLOR_WITH_FAST_BREATHING",
            action="refer_sc",
            message=(
                f"Palmar pallor and a respiratory rate above the limit for the age were recorded "
                f'on {visit.on.isoformat()}. The guideline (Table 4.14, p.46) lists "Severe '
                'pallor with respiratory distress (signs of anaemia)" for referral to '
                "stabilisation care."
            ),
            values=values,
            rule_keys=(RESPIRATORY_RATE,),
            source_reference=rules.source(RESPIRATORY_RATE),
        )
    )


def check_appetite(ctx, rules, out):
    code = "APPETITE_TEST"
    visit = _latest_visit(ctx)
    if visit is None or visit.rutf_test_code is None:
        return out.unchecked(code, "missing_data")
    if visit.rutf_test_code not in FAILED_APPETITE_CODES:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="refer_sc",
            message=(
                f'RUTF test recorded as "{visit.rutf_test_label}" on {visit.on.isoformat()}. The '
                'guideline (Table 4.14, p.46) lists "Failed appetite test" for referral to '
                "stabilisation care; staff judge whether this test failed."
            ),
            values={"rutf_test": visit.rutf_test_label, "on": _iso(visit.on)},
            source_reference=T414,
        )
    )


def check_dehydrated(ctx, rules, out):
    code = "DEHYDRATED"
    visit = _latest_visit(ctx)
    if visit is None or visit.dehydrated is None:
        return out.unchecked(code, "missing_data")
    if not visit.dehydrated:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="refer_sc",
            message=(
                f"Dehydrated recorded on {visit.on.isoformat()}. The guideline (Table 4.14, p.46) "
                'lists "Severe dehydration" for referral to stabilisation care; the card does not '
                "record the severity."
            ),
            values={"on": _iso(visit.on)},
            source_reference=T414,
        )
    )


# Admission -------------------------------------------------------------------------------------


def _severe_wasting(ctx, rules, entry):
    """True/False/None: MUAC or weight-for-height in the severe range on this entry."""
    muac = meets(entry.muac_mm, rules.comparison(SAM_MUAC))
    wfh, _ = wfh_at(ctx, rules, entry)
    band = None if wfh.band is None else wfh.band == "below_minus_3"
    if muac or band:
        return True
    if muac is None or band is None:
        return None
    return False


def admission_criteria(ctx, rules):
    """(muac_met, oedema_met, wfh_met) of Table 4.1 for the admission card; None = blank."""
    entry = ctx.admission
    muac = meets(entry.muac_mm, rules.comparison(ADMISSION_MUAC))
    eligible = {row["grade"] for row in rules.table(ADMISSION_OEDEMA, ("grade",))}
    oedema = None if entry.oedema_code is None else entry.oedema_label in eligible
    rules.comparison(ADMISSION_WHZ)
    wfh, _ = wfh_at(ctx, rules, entry)
    return muac, oedema, (None if wfh.band is None else wfh.band == "below_minus_3")


def check_admission_criteria(ctx, rules, out):
    code = "ADMISSION_CRITERIA_NOT_MET"
    if ctx.entry_category is None and ctx.entry_subtype is None:
        return out.unchecked(code, "missing_data")
    if ctx.entry_category != NEW_CASE and ctx.entry_subtype != RETURNED_DEFAULTER:
        return out.passed(code)
    try:
        met = admission_criteria(ctx, rules)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    if any(met):
        return out.passed(code)
    if None in met:
        return out.unchecked(code, "missing_data")
    entry = ctx.admission
    out.warn(
        Item(
            code=code,
            action="admission_check",
            message=(
                "The recorded admission MUAC, oedema and weight-for-height meet none of the "
                "criteria of Table 4.1 (p.36) for a new admission or a returned defaulter "
                "(MUAC < 11.5 cm, bilateral pitting oedema + or ++, WFH < -3 Z). Staff check the "
                "admission record."
            ),
            values={
                "muac_mm": entry.muac_mm,
                "oedema": entry.oedema_label,
                "weight_kg": _num(entry.weight_kg),
                "wfh_band": wfh_at(ctx, rules, entry)[0].band,
            },
            rule_keys=(ADMISSION_MUAC, ADMISSION_OEDEMA, ADMISSION_WHZ, *TABLE_KEYS.values()),
            source_reference=rules.source(ADMISSION_MUAC) or T41,
        )
    )


def check_oedema_grade_3(ctx, rules, out):
    code = "OEDEMA_GRADE_3"
    try:
        grade = rules.text(TRIAGE_OEDEMA)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    entries = {ctx.admission.on: ctx.admission, ctx.latest.on: ctx.latest}.values()
    found = [e for e in entries if e.oedema_label == grade and has_oedema(e)]
    if found:
        return out.warn(
            Item(
                code=code,
                action="refer_sc",
                message=(
                    f"Oedema {grade} recorded on {', '.join(e.on.isoformat() for e in found)}. "
                    "The guideline (Figure 3.3, p.35; Figure 3.2 note, p.32) lists severe oedema "
                    "(+++) for stabilisation care even without medical complications."
                ),
                values={"on": [_iso(e.on) for e in found], "oedema": grade},
                rule_keys=(TRIAGE_OEDEMA,),
                source_reference=rules.source(TRIAGE_OEDEMA) or FIG33,
            )
        )
    if any(e.oedema_code is None for e in entries):
        return out.unchecked(code, "missing_data")
    out.passed(code)


def check_marasmic_kwashiorkor(ctx, rules, out):
    code = "MARASMIC_KWASHIORKOR"
    entries = list({ctx.admission.on: ctx.admission, ctx.latest.on: ctx.latest}.values())
    results = []
    try:
        for entry in entries:
            oedema = has_oedema(entry)
            if oedema is False:
                results.append((entry, False))
            elif oedema is None:
                results.append((entry, None))
            else:
                results.append((entry, _severe_wasting(ctx, rules, entry)))
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    found = [entry for entry, result in results if result]
    if found:
        return out.warn(
            Item(
                code=code,
                action="refer_sc",
                message=(
                    "Oedema with MUAC or weight-for-height in the severe range recorded on "
                    f"{', '.join(e.on.isoformat() for e in found)}. The guideline (Figure 3.2 "
                    "note, p.32; Figure 3.3, p.35) calls this marasmic kwashiorkor and lists it "
                    "for stabilisation care even without medical complications."
                ),
                values={
                    "entries": [
                        {
                            "on": _iso(e.on),
                            "oedema": e.oedema_label,
                            "muac_mm": e.muac_mm,
                            "wfh_band": wfh_at(ctx, rules, e)[0].band,
                        }
                        for e in found
                    ]
                },
                rule_keys=(SAM_MUAC, *TABLE_KEYS.values()),
                source_reference=FIG33,
            )
        )
    if any(result is None for _, result in results):
        return out.unchecked(code, "missing_data")
    out.passed(code)


def check_age_and_weight(ctx, rules, out):
    age, source = age_months_on(ctx, ctx.admission_date)
    try:
        age_limit = rules.months(TRIAGE_AGE)
    except NoRule:
        out.unchecked("AGE_BELOW_6_MONTHS", "no_rule_value")
        out.unchecked("WEIGHT_BELOW_MINIMUM", "no_rule_value")
        return
    if age is None:
        out.unchecked("AGE_BELOW_6_MONTHS", "missing_data")
        out.unchecked("WEIGHT_BELOW_MINIMUM", "missing_data")
        return
    if age < age_limit:
        out.warn(
            Item(
                code="AGE_BELOW_6_MONTHS",
                action="refer_sc",
                message=(
                    f"Age at admission {age} months. The guideline (Figure 3.3, p.35) lists "
                    f"children under {age_limit} months for stabilisation care; RUTF is not "
                    "suitable at this age."
                ),
                values={"age_months": age, "age_from": source, "below_months": age_limit},
                rule_keys=(TRIAGE_AGE,),
                source_reference=rules.source(TRIAGE_AGE),
            )
        )
        out.passed("WEIGHT_BELOW_MINIMUM")
        return
    out.passed("AGE_BELOW_6_MONTHS")
    try:
        minimum = rules.comparison(TRIAGE_WEIGHT)
    except NoRule:
        return out.unchecked("WEIGHT_BELOW_MINIMUM", "no_rule_value")
    below = meets(ctx.admission.weight_kg, minimum)
    if below is None:
        return out.unchecked("WEIGHT_BELOW_MINIMUM", "missing_data")
    if not below:
        return out.passed("WEIGHT_BELOW_MINIMUM")
    out.warn(
        Item(
            code="WEIGHT_BELOW_MINIMUM",
            action="refer_sc",
            message=(
                f"Admission weight {ctx.admission.weight_kg} kg at {age} months. The guideline "
                f"(Figure 3.3, p.35) lists children over {age_limit} months and "
                f"{minimum[0]} {minimum[1]} kg for stabilisation care."
            ),
            values={
                "weight_kg": _num(ctx.admission.weight_kg),
                "age_months": age,
                "age_from": source,
            },
            rule_keys=(TRIAGE_WEIGHT, TRIAGE_AGE),
            source_reference=rules.source(TRIAGE_WEIGHT),
        )
    )


def check_admission_complication(ctx, rules, out):
    code = "ADMISSION_COMPLICATION"
    if not ctx.assessment_visible:
        return out.unchecked(code, "not_visible")
    assessment = ctx.assessment
    if assessment is None:
        return out.unchecked(code, "missing_data")
    try:
        high, low = rules.comparison(AXILLARY_HIGH), rules.comparison(AXILLARY_LOW)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    fast, detail = _fast_breathing(ctx, rules, ctx.admission_date, assessment.respiratory_rate)
    if fast is None and detail == "no_rule_value":
        return out.unchecked(code, "no_rule_value")
    signs = {
        "temperature": (
            None
            if assessment.temperature_c is None
            else bool(meets(assessment.temperature_c, high) or meets(assessment.temperature_c, low))
        ),
        "respiratory_rate": fast,
        "severe_dehydration": (
            None
            if assessment.dehydration_code is None
            else assessment.dehydration_code == SEVERE_DEHYDRATION
        ),
        "chest_indrawing": assessment.chest_indrawing,
    }
    found = sorted(name for name, value in signs.items() if value)
    if found:
        return out.warn(
            Item(
                code=code,
                action="refer_sc",
                message=(
                    f"Admission assessment records: {', '.join(found)}. The guideline (Table 3.2, "
                    "p.33; Table 4.14, p.46) lists medical complications for referral to "
                    "stabilisation care. Table 3.2 gives axillary temperature limits; the card "
                    "does not record where the temperature was taken."
                ),
                values={
                    "signs": found,
                    "temperature_c": _num(assessment.temperature_c),
                    "respiratory_rate_per_minute": assessment.respiratory_rate,
                },
                rule_keys=(AXILLARY_HIGH, AXILLARY_LOW, RESPIRATORY_RATE),
                source_reference=rules.source(AXILLARY_HIGH) or T32,
            )
        )
    if None in signs.values():
        return out.unchecked(code, "missing_data")
    out.passed(code)


def check_vitamin_a(ctx, rules, out):
    code = "VITAMIN_A_WITH_OEDEMA"
    oedema = has_oedema(ctx.admission)
    if oedema is None:
        return out.unchecked(code, "missing_data")
    if not oedema:
        return out.passed(code)
    oedema_dates = {e.on for e in ctx.series if has_oedema(e)}
    flags = {}
    values = {"admission_oedema": ctx.admission.oedema_label}
    if ctx.treatments_visible:
        given = sorted(d for d in ctx.vitamin_a_dates if d in oedema_dates)
        flags["vitamin_a_recorded_while_oedema_recorded"] = bool(given)
        values["vitamin_a_given_on"] = [_iso(d) for d in given]
    else:
        out.unchecked("VITAMIN_A_RECORD", "not_visible")
    extra = (
        " A vitamin A record exists on a date when oedema was recorded."
        if flags.get("vitamin_a_recorded_while_oedema_recorded")
        else ""
    )
    out.warn(
        Item(
            code=code,
            action="information",
            message=(
                'Oedema was recorded at admission. Annex 7 (p.83) says vitamin A: "Do NOT give '
                'to children with oedema"; the text on p.39 says that vitamin A should be given '
                "even if oedema is present if the child has signs and symptoms of vitamin A "
                "deficiency or measles." + extra
            ),
            values=values,
            source_reference=ANNEX7,
            flags=flags,
        )
    )


# Discharge criteria (Table 4.16) ---------------------------------------------------------------


def _status(results):
    if any(result is False for result in results):
        return "not_met"
    if any(result is None for result in results) or not results:
        return "cannot_be_checked"
    return "met"


def discharge_criteria(ctx, rules):
    """List of criteria per ticked admission criterion, or None when none is ticked.

    Raises NoRule. As printed in Table 4.16 (p.48): MUAC admissions need MUAC > 12.5 cm for 2
    consecutive weeks, sustained weight gain and clinically well; oedema admissions MUAC > 12.5
    cm, no oedema for 2 consecutive visits and clinically well; WFH admissions MUAC > 12.5 cm and
    WFH > -2 SD for 2 consecutive visits and clinically well. "Sustained weight gain" and
    "clinically well" are always left to staff.
    """
    visits = rules.integer(DISCHARGE_VISITS)
    muac_limit = rules.comparison(DISCHARGE_MUAC)
    last = list(ctx.series[-visits:]) if len(ctx.series) >= visits else None

    def over(entries, test):
        if entries is None:
            return "cannot_be_checked", []
        results = [test(entry) for entry in entries]
        return _status(results), [_iso(entry.on) for entry in entries]

    def muac(entry):
        return meets(entry.muac_mm, muac_limit)

    def no_oedema(entry):
        value = has_oedema(entry)
        return None if value is None else not value

    def wfh(entry):
        band = wfh_at(ctx, rules, entry)[0].band
        return None if band is None else band == "above_minus_2"

    criteria = []

    def add(basis, criterion, status_dates, judged=False):
        status, dates = ("staff_judge", []) if judged else status_dates
        criteria.append(
            {"admission_criterion": basis, "criterion": criterion, "status": status, "dates": dates}
        )

    if ctx.criterion_muac:
        add(
            "muac",
            f"MUAC {muac_limit[0]} {muac_limit[1]} mm at the last {visits} attended visits",
            over(last, muac),
        )
        add("muac", "Sustained weight gain", None, judged=True)
        add("muac", "Clinically well", None, judged=True)
    if ctx.criterion_oedema:
        add(
            "oedema",
            f"MUAC {muac_limit[0]} {muac_limit[1]} mm at the latest attended visit",
            over([ctx.latest], muac),
        )
        add("oedema", f"No oedema at the last {visits} attended visits", over(last, no_oedema))
        add("oedema", "Clinically well", None, judged=True)
    if ctx.criterion_wfh:
        rules.comparison(NORMAL_WHZ)
        add(
            "wfh",
            f"MUAC {muac_limit[0]} {muac_limit[1]} mm at the last {visits} attended visits",
            over(last, muac),
        )
        add(
            "wfh",
            f"Weight-for-height above -2 Z at the last {visits} attended visits",
            over(last, wfh),
        )
        add("wfh", "Clinically well", None, judged=True)
    return criteria or None


def check_discharge(ctx, rules, out):
    """Returns True when every measurable criterion is met (for FOUR_WEEKS and TWELVE_WEEKS)."""
    code = "DISCHARGE_CRITERIA"
    if len(ctx.series) <= 1:
        out.unchecked(code, "missing_data")
        return False
    try:
        criteria = discharge_criteria(ctx, rules)
    except NoRule:
        out.unchecked(code, "no_rule_value")
        return False
    if criteria is None:
        out.unchecked(code, "missing_data")
        return False
    measurable = [c for c in criteria if c["status"] != "staff_judge"]
    out.warn(
        Item(
            code=code,
            action="discharge_check",
            message=(
                "Discharge criteria of Table 4.16 (p.48) for the ticked admission criteria, as "
                "recorded. Each measurable criterion is shown as met, not met or cannot be "
                "checked; sustained weight gain and whether the child is clinically well are for "
                "staff to judge. No exit category is suggested."
            ),
            values={"criteria": criteria},
            rule_keys=(DISCHARGE_VISITS, DISCHARGE_MUAC, NORMAL_WHZ, *TABLE_KEYS.values()),
            source_reference=rules.source(DISCHARGE_MUAC) or T416,
        )
    )
    return bool(measurable) and all(c["status"] == "met" for c in measurable)


# Record checks ---------------------------------------------------------------------------------


def check_weight_ticks(ctx, rules, out):
    code = "WEIGHT_TICK_DIFFERS"
    entries = weighed(ctx)
    differences, compared = [], 0
    for previous, entry in zip(entries, entries[1:], strict=False):
        lower, same = entry.weight_kg < previous.weight_kg, entry.weight_kg == previous.weight_kg
        for tick, value, measured in (
            ("weight_loss", entry.weight_loss, lower),
            ("no_weight_change", entry.no_weight_change, same),
        ):
            if value is None:
                continue
            compared += 1
            if value != measured:
                differences.append(
                    {
                        "on": _iso(entry.on),
                        "tick": tick,
                        "ticked": value,
                        "weight_kg": _num(entry.weight_kg),
                        "previous_weight_kg": _num(previous.weight_kg),
                        "previous_on": _iso(previous.on),
                    }
                )
    if differences:
        return out.warn(
            Item(
                code=code,
                action="record_check",
                message=(
                    "The Weight loss or No change in weight tick differs from the recorded "
                    "weights (compared with the previous recorded weight). The recorded values "
                    "are kept; staff check them."
                ),
                values={"differences": differences},
                source_reference=ANNEX6,
            )
        )
    if not compared:
        return out.unchecked(code, "missing_data")
    out.passed(code)


def recorded_bands(z, severe, normal):
    """Bands that agree with a recorded WHO z-score (within the rounding allowance)."""
    if abs(z - severe) <= WFH_AGREEMENT:
        return {"below_minus_3", "minus_3_to_minus_2"}
    if abs(z - normal) <= WFH_AGREEMENT:
        return {"minus_3_to_minus_2", "at_minus_2", "above_minus_2"}
    if z < severe:
        return {"below_minus_3"}
    if z < normal:
        return {"minus_3_to_minus_2"}
    return {"above_minus_2"}


def check_wfh_record(ctx, rules, out):
    code = "WFH_DIFFERS"
    try:
        severe, normal = rules.comparison(SAM_WHZ)[1], rules.comparison(NORMAL_WHZ)[1]
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    differences, compared, unusable = [], 0, False
    for entry in ctx.series:
        if entry.wfh_value is None or entry.wfh_standard != WHO_Z_SCORE:
            continue
        result, height_on = wfh_at(ctx, rules, entry)
        if result.band is None:
            unusable = unusable or result.reason == "no_rule_value"
            continue
        compared += 1
        if result.band not in recorded_bands(Decimal(entry.wfh_value), severe, normal):
            differences.append(
                {
                    "on": _iso(entry.on),
                    "recorded_z_score": _num(entry.wfh_value),
                    "table_band": result.band,
                    "height_cm": _num(result.rounded_height_cm),
                    "height_on": _iso(height_on),
                }
            )
    if differences:
        return out.warn(
            Item(
                code=code,
                action="record_check",
                message=(
                    "The recorded weight-for-height z-score falls in a different band from the "
                    "Annex 14 table for the recorded weight and height. The recorded value is "
                    "kept (decision register P46); staff check it."
                ),
                values={"differences": differences},
                rule_keys=(SAM_WHZ, NORMAL_WHZ, *TABLE_KEYS.values()),
                source_reference=ANNEX14,
            )
        )
    if not compared:
        return out.unchecked(code, "no_rule_value" if unusable else "missing_data")
    out.passed(code)


def check_criterion_ticks(ctx, rules, out):
    code = "CRITERION_TICK_DIFFERS"
    entry = ctx.admission
    try:
        muac = meets(entry.muac_mm, rules.comparison(ADMISSION_MUAC))
        rules.comparison(ADMISSION_WHZ)
    except NoRule:
        return out.unchecked(code, "no_rule_value")
    wfh_result, _ = wfh_at(ctx, rules, entry)
    measured = {
        "muac": muac,
        "oedema": has_oedema(entry),
        "wfh": None if wfh_result.band is None else wfh_result.band == "below_minus_3",
    }
    ticked = {"muac": ctx.criterion_muac, "oedema": ctx.criterion_oedema, "wfh": ctx.criterion_wfh}
    differences = [
        {"criterion": name, "ticked": ticked[name], "measurement_meets": value}
        for name, value in measured.items()
        if value is not None and value != ticked[name]
    ]
    if differences:
        return out.warn(
            Item(
                code=code,
                action="record_check",
                message=(
                    "An admission criterion tick differs from the recorded admission measurement "
                    "(MUAC < 11.5 cm, oedema recorded, WFH < -3 Z from Annex 14). The recorded "
                    "values are kept; staff check them."
                ),
                values={
                    "differences": differences,
                    "muac_mm": entry.muac_mm,
                    "oedema": entry.oedema_label,
                    "wfh_band": wfh_result.band,
                },
                rule_keys=(ADMISSION_MUAC, ADMISSION_WHZ, *TABLE_KEYS.values()),
                source_reference=T41,
            )
        )
    if all(value is None for value in measured.values()):
        return out.unchecked(code, "missing_data")
    out.passed(code)


def _band_parts(code):
    """('above'|'below', limit) from a respiration band code such as age_6_12m_above_50."""
    *_, direction, number = code.split("_")
    if direction not in ("above", "below") or not number.isdigit():
        return None
    return direction, int(number)


def check_respiration_band(ctx, rules, out):
    code = "RESPIRATION_BAND_DIFFERS"
    if not ctx.assessment_visible:
        return out.unchecked(code, "not_visible")
    assessment = ctx.assessment
    if (
        assessment is None
        or assessment.respiration_band_code is None
        or assessment.respiratory_rate is None
    ):
        return out.unchecked(code, "missing_data")
    parts = _band_parts(assessment.respiration_band_code)
    if parts is None:
        return out.unchecked(code, "missing_data")
    direction, limit = parts
    rate = assessment.respiratory_rate
    differs = (direction == "above" and rate < limit) or (direction == "below" and rate > limit)
    if not differs:
        return out.passed(code)
    out.warn(
        Item(
            code=code,
            action="record_check",
            message=(
                f"The ticked respiration band ({direction} {limit}) differs from the recorded "
                f"count of {rate} per minute. The recorded values are kept; staff check them."
            ),
            values={"band": assessment.respiration_band_code, "rate_per_minute": rate},
            source_reference="2010 guideline, Annex 6 admission page",
        )
    )


# Facts -----------------------------------------------------------------------------------------


def ration_for(rules, weight_kg):
    rows = rules.table(
        RATION, ("weight_min_kg", "weight_max_kg", "sachets_per_day", "sachets_per_week")
    )
    weight = Decimal(weight_kg).quantize(WEIGHT_PRECISION, rounding=ROUND_HALF_UP)
    for row in rows:
        low = _number(row["weight_min_kg"])
        high = None if row["weight_max_kg"] is None else _number(row["weight_max_kg"])
        if weight >= low and (high is None or weight <= high):
            return {
                "weight_kg": str(weight),
                "weight_min_kg": str(low),
                "weight_max_kg": None if high is None else str(high),
                "sachets_per_day": str(row["sachets_per_day"]),
                "sachets_per_week": row["sachets_per_week"],
                "rule_key": RATION,
                "note": "Not compared with the sachets given.",
            }
    return {"weight_kg": str(weight), "reason": "below_first_band", "rule_key": RATION}


def facts(ctx, rules):
    entries = weighed(ctx)
    days = _days(ctx.admission_date, ctx.evaluated_on)
    series = []
    previous = None
    for entry in ctx.series:
        series.append(
            {
                "date": _iso(entry.on),
                "visit_position": entry.position,
                "weight_kg": _num(entry.weight_kg),
                "change_kg": (
                    None
                    if entry.weight_kg is None or previous is None
                    else str(entry.weight_kg - previous)
                ),
            }
        )
        if entry.weight_kg is not None:
            previous = entry.weight_kg
    gain = latest_gain(ctx)
    gain_value, gain_from, gain_to = gain if gain is not None else (None, None, None)
    wfh_fact = None
    if entries:
        result, height_on = wfh_at(ctx, rules, entries[-1])
        wfh_fact = {
            "on": _iso(entries[-1].on),
            "band": result.band,
            "reason": result.reason,
            "rounded_height_cm": _num(result.rounded_height_cm),
            "height_on": _iso(height_on),
            "position": result.row.position if result.row else None,
            "table_key": result.table_key,
        }
    if not entries:
        ration = {"reason": "missing_data", "rule_key": RATION}
    else:
        try:
            ration = ration_for(rules, entries[-1].weight_kg)
        except NoRule:
            ration = {"reason": "no_rule_value", "rule_key": RATION}
    age, source = age_months_on(ctx, ctx.evaluated_on)
    return {
        "admission_date": _iso(ctx.admission_date),
        "days_since_admission": days,
        "weeks_since_admission": days // DAYS_PER_WEEK,
        "weeks_note": WEEKS_NOTE,
        "age_months": age,
        "age_from": source,
        "weight_series": series,
        "latest_gain_g_per_kg_per_week": (
            None
            if gain is None
            else {
                "value": str(gain_value.quantize(GAIN_PRECISION, rounding=ROUND_HALF_UP)),
                "from": _iso(gain_from.on),
                "to": _iso(gain_to.on),
            }
        ),
        "latest_weight_for_height": wfh_fact,
        "ration": ration,
    }


# Entry point -----------------------------------------------------------------------------------


def _order(item):
    return ACTIONS.index(item.action), item.code


def evaluate(ctx: Context, rule_values) -> Evaluation:
    """All checks for one admission. ``rule_values`` maps rule keys to rule values."""
    rules = Rules(rule_values)
    out = Collector()
    _loss_or_static(ctx, rules, out, kind="loss")
    _loss_or_static(ctx, rules, out, kind="static")
    check_below_admission(ctx, rules, out)
    check_week3_below_admission(ctx, rules, out)
    check_oedema_onset(ctx, rules, out)
    check_oedema_week3(ctx, rules, out)
    check_low_weight_gain(ctx, rules, out)
    check_from_sc(ctx, rules, out)
    check_refused_sc(ctx, rules, out)
    check_temperature(ctx, rules, out)
    check_respiratory(ctx, rules, out)
    check_appetite(ctx, rules, out)
    check_dehydrated(ctx, rules, out)
    check_admission_criteria(ctx, rules, out)
    check_oedema_grade_3(ctx, rules, out)
    check_marasmic_kwashiorkor(ctx, rules, out)
    check_age_and_weight(ctx, rules, out)
    check_admission_complication(ctx, rules, out)
    check_vitamin_a(ctx, rules, out)
    all_met = check_discharge(ctx, rules, out)
    check_weeks(ctx, rules, out, all_met)
    check_weight_ticks(ctx, rules, out)
    check_wfh_record(ctx, rules, out)
    check_criterion_ticks(ctx, rules, out)
    check_respiration_band(ctx, rules, out)
    return Evaluation(
        facts=facts(ctx, rules),
        warnings=sorted(out.warnings, key=_order),
        cannot_be_checked=sorted(out.cannot, key=lambda u: u.code),
        checked_without_warning=sorted(set(out.ok)),
    )
