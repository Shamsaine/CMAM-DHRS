"""The monthly report's one read of rule values (Stage 20, decision register P71, P73, P80).

The only rule values the report uses: the Table 7.3 targets (p.69 [PDF 60]), the Figure 7.2
sending days (p.68 [59]) and the sachets in a carton (Table 7.4, p.72 [63]). They come from the
rule set in force, through the narrow evaluation read, and are never replaced by a constant: a
missing value is returned as missing and the report shows no target, date or box count.
This is the third and last consumer allowed by tests/unit/test_clinical_rules_isolation.py.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from cmam_dhrs.modules.clinical_rules.evaluation import get_values_for_evaluation

TARGET_KEYS = {
    "recovered": "reporting.target.recovered_rate_min",
    "died": "reporting.target.death_rate_max",
    "defaulter": "reporting.target.defaulter_rate_max",
}
DEADLINE_KEYS = {
    "facility_to_lga": "reporting.deadline_day.facility_to_lga",
    "lga_to_state": "reporting.deadline_day.lga_to_state",
    "state_to_federal": "reporting.deadline_day.state_to_federal",
}
SACHETS_PER_CARTON = "otp.rutf.sachets_per_carton"
KEYS = (*TARGET_KEYS.values(), *DEADLINE_KEYS.values(), SACHETS_PER_CARTON)


@dataclass(frozen=True)
class Target:
    rule_key: str
    operator: str
    value: Any
    unit: str | None
    status: str


@dataclass(frozen=True)
class ReportValues:
    rule_set_code: str | None
    rule_set_status: str | None
    targets: dict[str, Target]
    deadline_days: dict[str, int]
    sachets_per_carton: int | None


async def report_values(db, *, on_date: date) -> ReportValues:
    """The values in force on ``on_date``. Caller owns the transaction. Two statements."""
    found = await get_values_for_evaluation(db, "outpatient_care", KEYS, on_date=on_date)
    values = found.values
    targets = {}
    for name, key in TARGET_KEYS.items():
        row = values.get(key)
        if row is not None and row.value_type == "comparison":
            targets[name] = Target(
                rule_key=key,
                operator=row.value["operator"],
                value=row.value["value"],
                unit=row.unit,
                status=row.status,
            )
    days = {
        level: values[key].value
        for level, key in DEADLINE_KEYS.items()
        if key in values and values[key].value_type == "integer"
    }
    carton = values.get(SACHETS_PER_CARTON)
    return ReportValues(
        rule_set_code=found.rule_set_code,
        rule_set_status=found.rule_set_status,
        targets=targets,
        deadline_days=days,
        sachets_per_carton=carton.value if carton is not None and carton.value > 0 else None,
    )
