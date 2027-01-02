"""Stage 20: the counting function of the monthly report, without a database.

Boundaries of the month, rates and targets, classification, and generated histories: for random
valid sequences of admission, exit, transfer, cancel, death in transit, receipt and date
corrections over several months and sites (fixed seed), A + D - G = H for every place and month,
and each month starts where the last one ended.
"""

import random
from calendar import monthrange
from datetime import date, timedelta
from uuid import uuid4

import pytest

from cmam_dhrs.modules.reports.counting import (
    EnrollmentFact,
    admission_line,
    age_group,
    count,
    end_line,
    lines_of,
    meets,
    new_cases,
    percentage,
)

SITES = [uuid4() for _ in range(3)]


def fact(enrolled_on, ended_on=None, **changes):
    values = {
        "enrollment_id": uuid4(),
        "admission_id": uuid4(),
        "patient_id": uuid4(),
        "site_id": SITES[0],
        "enrolled_on": enrolled_on,
        "ended_on": ended_on,
        "category": "new_case",
        "subtype": "new_admission",
        "age_months": 26,
        "sex": "female",
        "referral_source": "community",
        "criterion_oedema": False,
        "criterion_muac": True,
        "criterion_wfh": False,
        "exit_category": "recovered" if ended_on else None,
        "transfer_to": None,
    }
    values.update(changes)
    return EnrollmentFact(**values)


def month(year, number):
    return date(year, number, 1), date(year, number, monthrange(year, number)[1])


# Boundaries -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("enrolled_on", "ended_on", "year", "number", "expected"),
    [
        # Admitted on the first day: D, not A.
        (date(2025, 3, 1), None, 2025, 3, {"d", "b1", "h"}),
        # Admitted on the last day: D and H.
        (date(2025, 3, 31), None, 2025, 3, {"d", "b1", "h"}),
        # Admitted the day before the month: A.
        (date(2025, 2, 28), None, 2025, 3, {"a", "h"}),
        # Exit on the first day: in A and G, not H.
        (date(2025, 2, 10), date(2025, 3, 1), 2025, 3, {"a", "g", "e1"}),
        # Exit on the last day: in G, not H.
        (date(2025, 2, 10), date(2025, 3, 31), 2025, 3, {"a", "g", "e1"}),
        # Exit the day after the month: still in H.
        (date(2025, 2, 10), date(2025, 4, 1), 2025, 3, {"a", "h"}),
        # February of a leap year.
        (date(2024, 2, 29), date(2024, 2, 29), 2024, 2, {"d", "b1", "g", "e1"}),
        (date(2024, 2, 29), None, 2024, 3, {"a", "h"}),
        # December to January.
        (date(2025, 12, 31), None, 2026, 1, {"a", "h"}),
        (date(2025, 12, 31), date(2026, 1, 1), 2025, 12, {"d", "b1", "h"}),
        (date(2025, 12, 31), date(2026, 1, 1), 2026, 1, {"a", "g", "e1"}),
        # Admission and exit on one day.
        (date(2025, 3, 3), date(2025, 3, 3), 2025, 3, {"d", "b1", "g", "e1"}),
    ],
)
def test_month_boundaries(enrolled_on, ended_on, year, number, expected):
    start, end = month(year, number)
    found = lines_of(fact(enrolled_on, ended_on), start, end)
    assert found == expected
    counts = count([fact(enrolled_on, ended_on)], start, end)
    assert counts["a"] + counts["d"] - counts["g"] == counts["h"]


# Rates and targets ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("count_", "denominator", "shown"),
    [(1, 3, "33.3"), (2, 3, "66.7"), (3, 4, "75.0"), (1, 10, "10.0"), (3, 20, "15.0")],
)
def test_percentage_is_rounded_half_up_to_one_decimal(count_, denominator, shown):
    assert percentage(count_, denominator) == shown


def test_74_96_is_shown_as_75_0_and_does_not_meet_more_than_75():
    # 1874 of 2500 = 74.96 %.
    assert percentage(1874, 2500) == "75.0"
    assert meets(1874, 2500, ">", 75) is False


@pytest.mark.parametrize(
    ("count_", "denominator", "operator", "value", "met"),
    [
        (3, 4, ">", 75, False),  # exactly 75 % does not meet "> 75 %"
        (76, 100, ">", 75, True),
        (1, 10, "<", 10, False),  # exactly 10 % does not meet "< 10 %"
        (9, 100, "<", 10, True),
        (3, 20, "<", 15, False),  # exactly 15 % does not meet "< 15 %"
        (14, 100, "<", 15, True),
        (3, 4, ">=", 75, True),
        (3, 4, ">", "74.99", True),
    ],
)
def test_targets_compare_the_exact_ratio(count_, denominator, operator, value, met):
    assert meets(count_, denominator, operator, value) is met


def test_no_discharges_has_no_denominator():
    start, end = month(2025, 3)
    counts = count([fact(date(2025, 3, 3))], start, end)
    assert counts.discharges == 0


# Classification -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "line"),
    [
        ({"age_months": 5}, "b2"),
        ({"age_months": 6}, "b1"),
        ({"age_months": 59}, "b1"),
        ({"age_months": 60}, "b2"),
        ({"age_months": None}, "nc"),
        ({"category": None, "subtype": None}, "nc"),
        ({"category": None, "subtype": "relapse"}, "b1"),
        ({"category": None, "subtype": "returned_defaulter", "age_months": None}, "c"),
        ({"category": "old_case", "subtype": None, "age_months": None}, "c"),
        ({"category": None, "subtype": None, "age_months": 20}, "nc"),
    ],
)
def test_classification(changes, line):
    assert admission_line(fact(date(2025, 3, 3), **changes)) == line


@pytest.mark.parametrize(
    ("age", "group"),
    [(None, "not_recorded"), (5, "under_6"), (6, "from_6_to_23"), (23, "from_6_to_23")]
    + [(24, "from_24_to_59"), (59, "from_24_to_59"), (60, "from_60")],
)
def test_age_groups(age, group):
    assert age_group(age) == group


def test_end_lines_and_new_cases():
    assert end_line(fact(date(2025, 3, 3), date(2025, 3, 9), exit_category="died")) == "e2"
    # A death in transit has both an exit "died" and a transfer: E2 only.
    died_in_transit = fact(
        date(2025, 3, 3), date(2025, 4, 2), exit_category="died", transfer_to="inpatient_care"
    )
    assert end_line(died_in_transit) == "e2"
    moved = fact(date(2025, 3, 3), date(2025, 3, 20), exit_category=None, transfer_to="x")
    assert end_line(moved) == "f"
    unexplained = fact(date(2025, 3, 3), date(2025, 3, 20), exit_category=None)
    assert end_line(unexplained) == "ux"
    start, end = month(2025, 3)
    facts = [
        fact(date(2025, 3, 3)),
        fact(date(2025, 3, 4), age_months=None),
        fact(date(2025, 3, 5), category="old_case", subtype="returned_defaulter"),
        fact(date(2025, 2, 5)),
    ]
    assert len(new_cases(facts, start, end)) == 2


# Generated histories --------------------------------------------------------------------------


def generated_history(rng, first_day, last_day):
    """Facts as the records would leave them after random valid sequences of admission, exit,
    transfer (cancelled, refused, not arrived, arrived with a receipt at another site, death in
    transit) and date corrections. One receipt creates a second enrollment (old case)."""
    facts = []
    span = (last_day - first_day).days
    for _ in range(300):
        site = rng.choice(SITES)
        enrolled = first_day + timedelta(days=rng.randrange(span))
        category = rng.choice(["new_case", "old_case", None])
        age = rng.choice([None, 3, 6, 26, 59, 62])
        step = rng.choice(["open", "exit", "transfer", "cancelled", "refused", "transit", "moved"])
        length = rng.randrange(0, 90)
        ended = enrolled + timedelta(days=length)
        if rng.random() < 0.2:  # a corrected exit or transfer date
            ended = enrolled + timedelta(days=rng.randrange(0, 120))
        base = {"site_id": site, "category": category, "age_months": age, "exit_category": None}
        if step in ("open", "cancelled", "refused") or ended > last_day:
            facts.append(fact(enrolled, None, **base))
        elif step == "exit":
            category_ = rng.choice(["recovered", "died", "defaulter", "non_recovered"])
            facts.append(fact(enrolled, ended, **{**base, "exit_category": category_}))
        elif step == "transit":
            facts.append(
                fact(enrolled, ended, **{**base, "exit_category": "died", "transfer_to": "otp"})
            )
        else:
            to = rng.choice(["inpatient_care", "outpatient_care"])
            facts.append(fact(enrolled, ended, **{**base, "transfer_to": to}))
            if step == "moved" and to == "outpatient_care":
                received = ended + timedelta(days=rng.randrange(0, 5))
                if received <= last_day:
                    other = rng.choice([s for s in SITES if s != site])
                    facts.append(
                        fact(
                            received,
                            None,
                            site_id=other,
                            category="old_case",
                            subtype="transfer_from_other_otp",
                            exit_category=None,
                        )
                    )
    return facts


def test_generated_histories_add_up_and_each_month_starts_where_the_last_ended():
    rng = random.Random(20260)
    for _ in range(5):
        facts = generated_history(rng, date(2025, 1, 1), date(2025, 12, 31))
        for places in ([SITES[0]], [SITES[1]], SITES):
            chosen = [f for f in facts if f.site_id in places]
            previous_h = 0
            for number in range(1, 13):
                start, end = month(2025, number)
                counts = count(chosen, start, end)
                assert counts["a"] + counts["d"] - counts["g"] == counts["h"]
                assert counts["a"] == previous_h
                assert counts["d"] == sum(counts[k] for k in ("b1", "b2", "c", "nc"))
                assert counts["g"] == counts.discharges + counts["f"] + counts["ux"]
                assert counts["ux"] == 0
                assert counts["f"] == counts.f_inpatient + counts.f_outpatient
                previous_h = counts["h"]
            # The places add up to all places.
        for number in range(1, 13):
            start, end = month(2025, number)
            whole = count(facts, start, end)
            parts = [count([f for f in facts if f.site_id == s], start, end) for s in SITES]
            for line in ("a", "d", "g", "h", "e1", "e2", "f"):
                assert whole[line] == sum(part[line] for part in parts)
