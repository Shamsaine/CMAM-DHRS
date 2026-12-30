"""Stage 18: the pure OTP warning checks (P31-P46), with the seeded rule values."""

import importlib.util
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest

from cmam_dhrs.modules.otp import warning_checks as wc
from cmam_dhrs.modules.otp.warning_checks import (
    AdmissionCard,
    AssessmentInput,
    Context,
    RuleInput,
    VisitInput,
    build_series,
    evaluate,
)

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _load(prefix):
    path = next(VERSIONS.glob(f"{prefix}_*.py"))
    spec = importlib.util.spec_from_file_location(f"m_{prefix}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RULES = {
    key: RuleInput(value_type, value, unit, f"2010 guideline, {location}")
    for module in (_load("5e7c2a91d4f3"), _load("c7f3a2d91e58"))
    for key, _, value_type, value, unit, location, _ in module.RULE_VALUES
}
ADM = date(2025, 3, 3)
OEDEMA = {
    None: (None, None),
    "no": ("no_oedema", "No oedema"),
    "+": ("plus", "+"),
    "++": ("plus_plus", "++"),
    "+++": ("plus_plus_plus", "+++"),
}


def day(n):
    return ADM + timedelta(days=n)


def card(weight="7.000", muac=110, oedema=None, height=None, **kw):
    code, label = OEDEMA[oedema]
    return AdmissionCard(
        admission_date=ADM,
        weight_kg=None if weight is None else D(weight),
        muac_mm=muac,
        oedema_code=code,
        oedema_label=label,
        height_cm=None if height is None else D(height),
        **kw,
    )


def visit(n, weight=None, oedema=None, order=None, muac=None, **kw):
    code, label = OEDEMA[oedema]
    kw["muac_mm"] = muac
    return VisitInput(
        visit_date=day(n),
        created_order=n if order is None else order,
        weight_kg=None if weight is None else D(weight),
        oedema_code=code,
        oedema_label=label,
        **kw,
    )


def weekly(*weights, start="7.000", **kw):
    return card(weight=start, **kw), [
        visit(7 * (i + 1), w) for i, w in enumerate(weights) if w is not None
    ]


def ctx(admission, visits, on=None, **kw):
    series = build_series(admission, visits)
    kw.setdefault("criterion_muac", True)
    kw.setdefault("age_months_at_admission", 24)
    kw.setdefault("sex", "male")
    return Context(evaluated_on=on or series[-1].on, series=series, **kw)


def run(context, rules=None):
    result = evaluate(context, RULES if rules is None else rules)
    return (
        {item.code: item for item in result.warnings},
        {item.code: item.reason for item in result.cannot_be_checked},
        set(result.checked_without_warning),
        result,
    )


def rules_with(**changes):
    rules = dict(RULES)
    for key, value in changes.items():
        key = key.replace("__", ".")
        if value is None:
            rules.pop(key)
        else:
            rules[key] = replace(rules[key], value=value)
    return rules


# Series ----------------------------------------------------------------------------------------


def test_series_merges_admission_and_visits_and_skips_absences():
    admission = card(weight="7.000", muac=None, oedema="+", height="70.0")
    visits = [
        visit(0, "6.900", muac=112, order=1),  # same date as admission: card weight wins
        visit(7, "7.100", order=2),
        visit(7, None, muac=113, order=3),  # newer visit without weight: weight from order 2
        visit(14, "9.000", outcome_code="absent", order=4),
        visit(21, "7.300", outcome_code="died", order=5),
        visit(28, "7.200", outcome_code="recovered", order=6),
    ]
    series = build_series(admission, visits)
    assert [e.on for e in series] == [ADM, day(7), day(28)]
    assert [e.position for e in series] == [1, 2, 3]
    assert series[0].weight_kg == D("7.000") and series[0].muac_mm == 112
    assert series[0].oedema_label == "+" and series[0].has_visit
    assert series[1].weight_kg == D("7.100") and series[1].muac_mm == 113


# Weight loss and static weight ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("weights", "hv", "refer"),
    [
        (("6.900",), False, False),
        (("6.900", "6.800"), True, False),
        (("6.900", "6.800", "6.700"), False, True),
        (("6.900", "6.800", "6.700", "6.600"), False, True),
        (("6.900", "7.000", "6.900", "6.800"), True, False),  # interrupted by a gain
        (("6.900", "6.900", "6.800"), False, False),  # interrupted by an equal weight
    ],
)
def test_weight_loss_counts(weights, hv, refer):
    warnings, cannot, ok, _ = run(ctx(*weekly(*weights)))
    assert ("WEIGHT_LOSS_HOME_VISIT" in warnings) is hv
    assert ("WEIGHT_LOSS_REFER" in warnings) is refer
    if refer:
        assert warnings["WEIGHT_LOSS_REFER"].action == "refer_sc"
        assert warnings["WEIGHT_LOSS_REFER"].values["count"] >= 3


def test_absence_is_not_a_visit_and_a_visit_without_weight_is_flagged():
    admission, visits = weekly("6.900", "6.800")
    warnings, *_ = run(ctx(admission, [*visits, visit(21, "9.9", outcome_code="absent")]))
    assert "WEIGHT_LOSS_HOME_VISIT" in warnings
    assert not warnings["WEIGHT_LOSS_HOME_VISIT"].flags["weight_missing_between"]
    gap = [visit(7, "6.900"), visit(14, None, muac=111), visit(21, "6.800")]
    warnings, *_ = run(ctx(card(), gap))
    assert warnings["WEIGHT_LOSS_HOME_VISIT"].flags["weight_missing_between"]


@pytest.mark.parametrize(
    ("weights", "hv", "refer"),
    [
        (("7.000",), False, False),  # 2 equal weights
        (("7.000", "7.0"), True, False),  # 3
        (("7.000", "7.0", "7.00"), False, True),  # 4: referral version only
        (("7.000", "7.0", "7.00", "7"), False, True),  # 5
    ],
)
def test_static_weight_counts(weights, hv, refer):
    warnings, *_ = run(ctx(*weekly(*weights)))
    assert ("STATIC_WEIGHT_HOME_VISIT" in warnings) is hv
    assert ("STATIC_WEIGHT_REFER" in warnings) is refer


def test_six_point_five_equals_six_point_five_hundred():
    warnings, *_ = run(ctx(*weekly("6.5", "6.500", start="6.50")))
    assert warnings["STATIC_WEIGHT_HOME_VISIT"].values["count"] == 3


def test_oedema_in_the_window_marks_possible_oedema_loss():
    admission, visits = weekly("6.900", "6.800", oedema="++")
    warnings, *_ = run(ctx(admission, visits))
    assert warnings["WEIGHT_LOSS_HOME_VISIT"].flags["possible_oedema_loss"]
    assert warnings["WEIGHT_LOSS_HOME_VISIT"].action == "home_visit"  # never hidden (P37)
    admission, visits = weekly("6.900", "6.800", oedema="no")
    warnings, *_ = run(ctx(admission, visits))
    assert not warnings["WEIGHT_LOSS_HOME_VISIT"].flags["possible_oedema_loss"]


def test_too_few_weights_cannot_be_checked():
    _, cannot, _, _ = run(ctx(card(), []))
    assert cannot["WEIGHT_LOSS_REFER"] == cannot["STATIC_WEIGHT_HOME_VISIT"] == "missing_data"


# Below admission weight -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("weights", "expected"),
    [
        (("6.900",), False),  # visit 2 is before the Annex 6 mark at visit 3
        (("7.100", "6.900"), True),  # visit 3
        (("7.100", "7.200", "7.000"), False),  # equal to admission weight is not below
    ],
)
def test_below_admission_weight_from_visit_3(weights, expected):
    warnings, *_ = run(ctx(*weekly(*weights)))
    assert ("BELOW_ADMISSION_WEIGHT" in warnings) is expected


@pytest.mark.parametrize(("days", "expected"), [(20, False), (21, True)])
def test_week3_below_admission_weight(days, expected):
    admission = card()
    visits = [visit(7, "7.100"), visit(days, "6.900")]
    warnings, _, ok, _ = run(ctx(admission, visits))
    assert ("WEEK3_BELOW_ADMISSION_WEIGHT" in warnings) is expected
    # Only for children admitted on MUAC or WFH.
    warnings, _, ok, _ = run(ctx(admission, visits, criterion_muac=False, criterion_oedema=True))
    assert "WEEK3_BELOW_ADMISSION_WEIGHT" not in warnings and "WEEK3_BELOW_ADMISSION_WEIGHT" in ok


# Oedema -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grades", "outcome"),
    [
        ((None, "+"), "missing_data"),
        (("no", "+"), "warn"),
        (("no", "++"), "warn"),
        (("no", "+++"), "warn"),
        (("no", None, "+"), "warn"),
        (("+", "+"), "ok"),
        (("no", "no"), "ok"),
        (("+", "no"), "ok"),
        (("+", None), "missing_data"),
        ((None, None), "missing_data"),
        ((None,), "missing_data"),
    ],
)
def test_oedema_onset(grades, outcome):
    admission = card(oedema=grades[0])
    visits = [visit(7 * i, "7.0", grade) for i, grade in enumerate(grades[1:], start=1)]
    warnings, cannot, ok, _ = run(ctx(admission, visits))
    if outcome == "warn":
        assert warnings["OEDEMA_ONSET"].action == "refer_sc"
    elif outcome == "ok":
        assert "OEDEMA_ONSET" in ok
    else:
        assert cannot["OEDEMA_ONSET"] == outcome


@pytest.mark.parametrize(
    ("admission_grade", "days", "latest", "outcome"),
    [
        ("+", 20, "+", "ok"),
        ("+", 21, "+", "warn"),
        ("++", 21, "+", "warn"),
        ("+", 21, "no", "ok"),
        ("+", 21, None, "missing_data"),
        ("no", 21, "+", "ok"),
        (None, 21, "+", "missing_data"),
    ],
)
def test_oedema_week3(admission_grade, days, latest, outcome):
    warnings, cannot, ok, _ = run(ctx(card(oedema=admission_grade), [visit(days, "7.0", latest)]))
    if outcome == "warn":
        assert "not disappearing at week 3" in warnings["OEDEMA_WEEK3"].message
    elif outcome == "ok":
        assert "OEDEMA_WEEK3" in ok
    else:
        assert cannot["OEDEMA_WEEK3"] == outcome


def test_oedema_grade_3_and_marasmic_kwashiorkor():
    warnings, *_ = run(ctx(card(oedema="+++", muac=130), [visit(7, "7.1", "+++", muac=130)]))
    assert warnings["OEDEMA_GRADE_3"].action == "refer_sc"
    assert "MARASMIC_KWASHIORKOR" not in warnings
    warnings, *_ = run(ctx(card(oedema="+", muac=114), [visit(7, "7.1", "no", muac=118)]))
    assert warnings["MARASMIC_KWASHIORKOR"].values["entries"][0]["on"] == ADM.isoformat()
    warnings, cannot, ok, _ = run(
        ctx(card(oedema="+", muac=115), [visit(7, "7.1", "no", muac=118)])
    )
    assert "MARASMIC_KWASHIORKOR" in cannot  # WFH not measurable without a height
    warnings, cannot, ok, _ = run(
        ctx(
            card(oedema="+", muac=115, height="80.5", weight="9.5"),
            [visit(7, "9.6", "no", muac=118)],
        )
    )
    assert "MARASMIC_KWASHIORKOR" in ok


# Weight gain ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("days", "expected"), [(7, None), (14, "17.5")])
def test_low_weight_gain_exactly_on_the_limit(days, expected):
    warnings, *_ = run(ctx(card(weight="5.000"), [visit(days, "5.175")]))
    if expected is None:
        assert "LOW_WEIGHT_GAIN" not in warnings
    else:
        item = warnings["LOW_WEIGHT_GAIN"]
        assert item.values["gain_g_per_kg_per_week"] == expected
        assert item.action == "investigate"


def test_low_weight_gain_with_oedema_is_information():
    warnings, *_ = run(ctx(card(weight="5.000", oedema="+"), [visit(14, "5.175", "+")]))
    item = warnings["LOW_WEIGHT_GAIN"]
    assert item.action == "information" and item.flags["possible_oedema_loss"]


# Weeks ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "four", "twelve"),
    [(27, False, False), (28, True, False), (83, True, False), (84, True, True)],
)
def test_four_and_twelve_weeks(days, four, twelve):
    warnings, *_ = run(ctx(card(), [visit(7, "7.1", muac=118)], on=day(days)))
    assert ("FOUR_WEEKS" in warnings) is four and ("TWELVE_WEEKS" in warnings) is twelve
    if twelve:
        assert "four months" in warnings["TWELVE_WEEKS"].message
        assert warnings["TWELVE_WEEKS"].action == "information"


def test_weeks_not_shown_when_measurable_criteria_are_met():
    visits = [visit(7, "7.2", muac=126), visit(14, "7.4", muac=127)]
    warnings, *_ = run(ctx(card(), visits, on=day(90)))
    assert "FOUR_WEEKS" not in warnings and "TWELVE_WEEKS" not in warnings


def test_from_sc_first_week_and_refused_sc():
    admission = card()
    warnings, cannot, ok, _ = run(ctx(admission, [], on=day(6), from_sc=True))
    assert warnings["FROM_SC_FIRST_WEEK"].action == "home_visit"
    _, _, ok, _ = run(ctx(admission, [], on=day(7), from_sc=True))
    assert "FROM_SC_FIRST_WEEK" in ok
    _, cannot, _, _ = run(ctx(admission, [], on=day(3), from_sc=None))
    assert cannot["FROM_SC_FIRST_WEEK"] == "missing_data"
    _, cannot, _, _ = run(ctx(admission, []))
    assert cannot["REFUSED_SC"] == "not_visible"
    warnings, *_ = run(ctx(admission, [], transfers_visible=True, refused_sc_dates=(day(2),)))
    assert warnings["REFUSED_SC"].action == "home_visit"


# Latest attended visit --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("age", "rate", "expected"),
    [
        (11, 50, False),
        (11, 51, True),
        (12, 40, False),
        (12, 41, True),
        (59, 40, False),
        (59, 41, True),
        (60, 30, False),
        (60, 31, True),
    ],
)
def test_respiratory_rate_by_age(age, rate, expected):
    context = ctx(card(), [visit(0, respiratory_rate=rate)], age_months_at_admission=age)
    warnings, *_ = run(context)
    assert ("RESPIRATORY_RATE" in warnings) is expected


def test_age_from_date_of_birth_or_admission_age():
    dob = ADM - timedelta(days=370)  # 12 whole months at admission
    warnings, *_ = run(
        ctx(card(), [visit(0, respiratory_rate=41)], date_of_birth=dob, age_months_at_admission=3)
    )
    assert warnings["RESPIRATORY_RATE"].values["age_from"] == "date_of_birth"
    assert warnings["RESPIRATORY_RATE"].values["age_months"] == 12
    later = [visit(35, respiratory_rate=41)]  # 11 months at admission + 1 whole month
    warnings, *_ = run(ctx(card(), later, age_months_at_admission=11))
    assert warnings["RESPIRATORY_RATE"].values["age_from"] == "age_at_admission"
    assert warnings["RESPIRATORY_RATE"].values["above_per_minute"] == 40
    _, cannot, _, _ = run(ctx(card(), later, age_months_at_admission=None))
    assert cannot["RESPIRATORY_RATE"] == "missing_data"
    _, cannot, _, _ = run(ctx(card(), later, age_months_at_admission=0))
    assert cannot["RESPIRATORY_RATE"] == "no_rule_value"  # no printed band under 2 months


def test_pallor_only_with_fast_breathing():
    fast = [visit(0, respiratory_rate=45, palmar_pallor=True)]
    warnings, *_ = run(ctx(card(), fast))
    assert {"RESPIRATORY_RATE", "PALLOR_WITH_FAST_BREATHING"} <= set(warnings)
    warnings, _, ok, _ = run(ctx(card(), [visit(0, respiratory_rate=40, palmar_pallor=True)]))
    assert "PALLOR_WITH_FAST_BREATHING" in ok
    _, cannot, _, _ = run(ctx(card(), [visit(0, respiratory_rate=45)]))
    assert cannot["PALLOR_WITH_FAST_BREATHING"] == "missing_data"


@pytest.mark.parametrize(
    ("temperature", "expected"),
    [("39.0", False), ("39.1", True), ("35.0", False), ("34.9", True), ("38.5", False)],
)
def test_follow_up_temperature_uses_table_4_14(temperature, expected):
    warnings, *_ = run(ctx(card(), [visit(0, temperature_c=D(temperature))]))
    assert ("TEMPERATURE" in warnings) is expected
    if expected:
        assert "does not record where the temperature was taken" in warnings["TEMPERATURE"].message


@pytest.mark.parametrize(
    ("code", "label", "expected"),
    [("good", "Good", False), ("poor", "Poor", True), ("refused", "Refused", True)],
)
def test_appetite_test(code, label, expected):
    warnings, *_ = run(ctx(card(), [visit(0, rutf_test_code=code, rutf_test_label=label)]))
    assert ("APPETITE_TEST" in warnings) is expected
    if expected:
        assert f'"{label}"' in warnings["APPETITE_TEST"].message


def test_dehydrated_and_no_visit():
    warnings, *_ = run(ctx(card(), [visit(0, dehydrated=True)]))
    assert "does not record the severity" in warnings["DEHYDRATED"].message
    _, cannot, _, _ = run(ctx(card(), []))
    for code in ("TEMPERATURE", "RESPIRATORY_RATE", "APPETITE_TEST", "DEHYDRATED"):
        assert cannot[code] == "missing_data"


# Admission --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("muac", "oedema", "outcome"),
    [
        (114, "no", "ok"),
        (115, "no", "missing_data"),  # WFH not measurable (no height): cannot be checked
        (115, "+", "ok"),
        (115, "+++", "missing_data"),
        (None, None, "missing_data"),
    ],
)
def test_admission_criteria(muac, oedema, outcome):
    context = ctx(card(muac=muac, oedema=oedema), [], entry_category="new_case")
    warnings, cannot, ok, _ = run(context)
    if outcome == "ok":
        assert "ADMISSION_CRITERIA_NOT_MET" in ok
    else:
        assert cannot["ADMISSION_CRITERIA_NOT_MET"] == outcome


def test_admission_criteria_not_met_when_all_three_are_measured():
    admission = card(muac=120, oedema="no", height="80.5", weight="8.5")
    warnings, *_ = run(ctx(admission, [], entry_subtype="returned_defaulter"))
    assert warnings["ADMISSION_CRITERIA_NOT_MET"].action == "admission_check"
    _, _, ok, _ = run(ctx(admission, [], entry_category="old_case", entry_subtype="relapse"))
    assert "ADMISSION_CRITERIA_NOT_MET" in ok
    warnings, *_ = run(
        ctx(card(muac=120, oedema="no", height="80.5", weight="8.2"), [], entry_category="new_case")
    )
    assert "ADMISSION_CRITERIA_NOT_MET" not in warnings  # 8.2 < 8.3: WFH below -3


@pytest.mark.parametrize(
    ("age", "weight", "codes"),
    [(5, "3.0", {"AGE_BELOW_6_MONTHS"}), (6, "3.4", {"WEIGHT_BELOW_MINIMUM"}), (6, "3.5", set())],
)
def test_age_and_minimum_weight(age, weight, codes):
    warnings, *_ = run(ctx(card(weight=weight), [], age_months_at_admission=age))
    assert {"AGE_BELOW_6_MONTHS", "WEIGHT_BELOW_MINIMUM"} & set(warnings) == codes


def test_admission_complication_needs_the_assessment():
    _, cannot, _, _ = run(ctx(card(), []))
    assert cannot["ADMISSION_COMPLICATION"] == "not_visible"
    assert cannot["RESPIRATION_BAND_DIFFERS"] == "not_visible"
    hot = AssessmentInput(
        temperature_c=D("38.5"), respiratory_rate=30, dehydration_code="none", chest_indrawing=False
    )
    warnings, *_ = run(ctx(card(), [], assessment_visible=True, assessment=hot))
    assert warnings["ADMISSION_COMPLICATION"].values["signs"] == ["temperature"]
    calm = replace(hot, temperature_c=D("38.4"))
    _, _, ok, _ = run(ctx(card(), [], assessment_visible=True, assessment=calm))
    assert "ADMISSION_COMPLICATION" in ok
    _, cannot, _, _ = run(
        ctx(card(), [], assessment_visible=True, assessment=replace(calm, chest_indrawing=None))
    )
    assert cannot["ADMISSION_COMPLICATION"] == "missing_data"
    severe = replace(calm, dehydration_code="severe", chest_indrawing=True)
    warnings, *_ = run(ctx(card(), [], assessment_visible=True, assessment=severe))
    assert warnings["ADMISSION_COMPLICATION"].values["signs"] == [
        "chest_indrawing",
        "severe_dehydration",
    ]


def test_vitamin_a_with_oedema():
    admission = card(oedema="+")
    warnings, cannot, _, _ = run(ctx(admission, []))
    item = warnings["VITAMIN_A_WITH_OEDEMA"]
    assert item.action == "information" and "Do NOT give" in item.message
    assert cannot["VITAMIN_A_RECORD"] == "not_visible"
    warnings, *_ = run(ctx(admission, [], treatments_visible=True, vitamin_a_dates=(ADM,)))
    assert warnings["VITAMIN_A_WITH_OEDEMA"].flags["vitamin_a_recorded_while_oedema_recorded"]
    warnings, *_ = run(ctx(admission, [], treatments_visible=True, vitamin_a_dates=(day(9),)))
    assert not warnings["VITAMIN_A_WITH_OEDEMA"].flags["vitamin_a_recorded_while_oedema_recorded"]


# Discharge criteria -----------------------------------------------------------------------------


def _criteria(warnings):
    return {
        (c["admission_criterion"], c["criterion"].split(" at ")[0]): c["status"]
        for c in warnings["DISCHARGE_CRITERIA"].values["criteria"]
    }


@pytest.mark.parametrize(
    ("muacs", "status"),
    [
        ((125, 126), "not_met"),
        ((126, 127), "met"),
        ((126, None), "cannot_be_checked"),
        ((114, 126), "not_met"),
    ],
)
def test_discharge_muac(muacs, status):
    visits = [visit(7 * (i + 1), "7.1", muac=m) for i, m in enumerate(muacs)]
    warnings, *_ = run(ctx(card(), visits))
    criteria = _criteria(warnings)
    assert criteria[("muac", "MUAC > 125 mm")] == status
    assert criteria[("muac", "Sustained weight gain")] == "staff_judge"
    assert criteria[("muac", "Clinically well")] == "staff_judge"
    text = warnings["DISCHARGE_CRITERIA"].message.lower()
    assert "ready" not in text and "recovered" not in text


def test_discharge_oedema_and_wfh_together():
    admission = card(oedema="+", height="80.0", weight="8.0")
    visits = [visit(7, "9.0", "no", muac=126), visit(14, "9.1", None, muac=126)]
    warnings, *_ = run(
        ctx(admission, visits, criterion_muac=False, criterion_oedema=True, criterion_wfh=True)
    )
    criteria = _criteria(warnings)
    assert criteria[("oedema", "MUAC > 125 mm")] == "met"
    assert criteria[("oedema", "No oedema")] == "cannot_be_checked"  # a blank is never "no"
    assert criteria[("wfh", "Weight-for-height above -2 Z")] == "met"  # boys 80 cm: -2 is 8.9
    assert {c for c in criteria if c[0] == "muac"} == set()


def test_discharge_needs_a_visit_and_a_ticked_criterion():
    _, cannot, _, _ = run(ctx(card(), []))
    assert cannot["DISCHARGE_CRITERIA"] == "missing_data"
    _, cannot, _, _ = run(ctx(card(), [visit(7, "7.1")], criterion_muac=False))
    assert cannot["DISCHARGE_CRITERIA"] == "missing_data"


# Record checks ----------------------------------------------------------------------------------


def test_record_checks():
    visits = [
        visit(7, "6.900", weight_loss=False, no_weight_change=False),
        visit(14, "6.900", weight_loss=False, no_weight_change=True),
    ]
    warnings, *_ = run(ctx(card(), visits))
    assert [d["on"] for d in warnings["WEIGHT_TICK_DIFFERS"].values["differences"]] == [
        day(7).isoformat()
    ]
    z = card(
        muac=110, height="80.5", weight="8.2", wfh_value=D("-2.97"), wfh_standard="who_z_score"
    )
    warnings, _, ok, _ = run(ctx(z, []))
    assert "WFH_DIFFERS" in ok  # within 0.05 of -3 agrees with below -3
    z = replace(z, wfh_value=D("-2.5"))
    warnings, *_ = run(ctx(z, []))
    assert warnings["WFH_DIFFERS"].values["differences"][0]["table_band"] == "below_minus_3"
    warnings, *_ = run(ctx(card(muac=110, oedema="no"), [], criterion_oedema=True))
    diffs = warnings["CRITERION_TICK_DIFFERS"].values["differences"]
    assert diffs == [{"criterion": "oedema", "ticked": True, "measurement_meets": False}]


@pytest.mark.parametrize(
    ("band", "rate", "differs"),
    [
        ("age_6_12m_above_50", 50, False),
        ("age_6_12m_below_50", 50, False),
        ("age_6_12m_above_50", 49, True),
        ("age_6_12m_below_50", 51, True),
        ("age_12_59m_above_40", 40, False),
        ("age_12_59m_below_40", 41, True),
    ],
)
def test_respiration_band_differs(band, rate, differs):
    assessment = AssessmentInput(respiratory_rate=rate, respiration_band_code=band)
    warnings, *_ = run(ctx(card(), [], assessment_visible=True, assessment=assessment))
    assert ("RESPIRATION_BAND_DIFFERS" in warnings) is differs


# Rule values ------------------------------------------------------------------------------------


def test_changing_or_removing_a_rule_value_changes_the_result():
    context = ctx(*weekly("6.900"))
    assert "WEIGHT_LOSS_HOME_VISIT" not in run(context)[0]
    assert (
        "WEIGHT_LOSS_HOME_VISIT"
        in run(context, rules_with(otp__home_visit__weight_loss_visits=1))[0]
    )
    _, cannot, *_ = run(context, rules_with(otp__home_visit__weight_loss_visits=None))
    assert cannot["WEIGHT_LOSS_HOME_VISIT"] == "no_rule_value"
    wrong_type = dict(RULES)
    wrong_type["otp.refer_sc.temperature_above_c"] = RuleInput("integer", 39, "celsius")
    _, cannot, *_ = run(ctx(card(), [visit(0, temperature_c=D("40"))]), wrong_type)
    assert cannot["TEMPERATURE"] == "no_rule_value"


def test_no_rule_set_in_force_checks_nothing_by_a_constant():
    admission = card(oedema="+++", muac=100, height="80.5", weight="7.0")
    visits = [visit(7, "6.9", "+++", temperature_c=D("40"), respiratory_rate=70)]
    warnings, cannot, ok, result = run(ctx(admission, visits, on=day(100)), rules={})
    rule_based = {
        "WEIGHT_LOSS_REFER",
        "WEIGHT_LOSS_HOME_VISIT",
        "STATIC_WEIGHT_REFER",
        "BELOW_ADMISSION_WEIGHT",
        "WEEK3_BELOW_ADMISSION_WEIGHT",
        "OEDEMA_WEEK3",
        "LOW_WEIGHT_GAIN",
        "FROM_SC_FIRST_WEEK",
        "FOUR_WEEKS",
        "TWELVE_WEEKS",
        "TEMPERATURE",
        "RESPIRATORY_RATE",
        "OEDEMA_GRADE_3",
        "MARASMIC_KWASHIORKOR",
        "AGE_BELOW_6_MONTHS",
        "DISCHARGE_CRITERIA",
        "WFH_DIFFERS",
        "CRITERION_TICK_DIFFERS",
    }
    assert {code for code, reason in cannot.items() if reason == "no_rule_value"} >= rule_based
    assert not rule_based & set(warnings)
    assert result.facts["ration"]["reason"] == "no_rule_value"
    assert result.facts["latest_weight_for_height"]["reason"] == "no_rule_value"


# Facts, order and wording -----------------------------------------------------------------------


def _busy_context():
    admission = card(weight="7.000", muac=110, oedema="+", height="70.0")
    visits = [
        visit(7, "6.900", "no", weight_loss=False),
        visit(14, "6.800", "+++", muac=112, respiratory_rate=60, palmar_pallor=True),
        visit(
            21,
            "6.700",
            "+",
            temperature_c=D("39.5"),
            dehydrated=True,
            rutf_test_code="poor",
            rutf_test_label="Poor",
            respiratory_rate=60,
            palmar_pallor=True,
        ),
    ]
    return ctx(
        admission,
        visits,
        on=day(90),
        from_sc=True,
        transfers_visible=True,
        refused_sc_dates=(day(5),),
        criterion_oedema=True,
        criterion_wfh=True,
        entry_category="new_case",
    )


def test_facts_order_and_wording():
    warnings, cannot, ok, result = run(_busy_context())
    actions = [item.action for item in result.warnings]
    assert actions == sorted(actions, key=wc.ACTIONS.index)
    facts = result.facts
    assert facts["weeks_since_admission"] == 12 and "this OTP admission" in facts["weeks_note"]
    assert facts["weight_series"][1]["change_kg"] == "-0.100"
    assert facts["ration"]["sachets_per_day"] == "2.5"  # 6.7 kg: 5.5-6.9 band
    assert facts["latest_gain_g_per_kg_per_week"]["value"] == "-14.7"
    forbidden = (
        "must",
        "should be discharged",
        "is ready",
        "recovered",
        "diagnos",
        "malnourished",
        "hiv",
    )
    for item in result.warnings:
        lowered = item.message.lower()
        assert not any(word in lowered for word in forbidden), (item.code, item.message)
        assert item.action in wc.ACTIONS and item.source_reference
    assert not any(word in wc.NOTE.lower() for word in ("must", "recovered"))
    assert "no warning does not mean that the child is well" in wc.NOTE.lower()
    assert {u.reason for u in result.cannot_be_checked} <= set(wc.REASONS)


def test_ration_below_the_first_band():
    _, _, _, result = run(ctx(card(weight="3.44"), []))
    assert result.facts["ration"]["reason"] == "below_first_band"
    _, _, _, result = run(ctx(card(weight="3.45"), []))
    assert result.facts["ration"]["sachets_per_day"] == "1.5"
