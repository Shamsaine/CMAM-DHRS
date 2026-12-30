"""The one evaluation read of rule values allowed outside this module (Stage 18).

``get_values_for_evaluation`` returns plain, frozen data objects for a fixed list of rule keys
from the same rule set in force as the display read (``display.rule_set_in_force``), so that the
advisory warnings compare a child's recorded data only with governed values. It never receives
patient data and never compares anything itself. Its single permitted consumer is
``cmam_dhrs.modules.otp.warning_service`` (enforced by tests/unit/test_clinical_rules_isolation.py).
A missing set or value is returned as missing; the consumer reports the affected checks as
"cannot be checked" and never falls back to a constant.
"""

from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any

from cmam_dhrs.modules.clinical_rules.display import rule_set_in_force, values_of


@dataclass(frozen=True)
class EvaluationRuleValue:
    rule_key: str
    value_type: str
    value: Any
    unit: str | None
    status: str
    source_reference: str


@dataclass(frozen=True)
class EvaluationRuleSet:
    """The rule set in force on ``on_date`` and the requested values found in it, by key.

    ``rule_set_code`` and ``rule_set_status`` are None and ``values`` is empty when no set is in
    force.
    """

    rule_set_code: str | None
    rule_set_status: str | None
    values: MappingProxyType


async def get_values_for_evaluation(db, component_code, rule_keys, *, on_date: date):
    """Values of ``rule_keys`` for ``component_code`` (or all components). Caller owns the
    transaction. Two statements: the set in force and its values."""
    rule_set = await rule_set_in_force(db, on_date=on_date)
    if rule_set is None:
        return EvaluationRuleSet(None, None, MappingProxyType({}))
    rows = await values_of(db, rule_set, component_code, rule_keys)
    return EvaluationRuleSet(
        rule_set_code=rule_set.code,
        rule_set_status=rule_set.status,
        values=MappingProxyType(
            {
                row.rule_key: EvaluationRuleValue(
                    rule_key=row.rule_key,
                    value_type=row.value_type,
                    value=row.value,
                    unit=row.unit,
                    status=row.status,
                    source_reference=row.source_reference,
                )
                for row in rows
            }
        ),
    )
