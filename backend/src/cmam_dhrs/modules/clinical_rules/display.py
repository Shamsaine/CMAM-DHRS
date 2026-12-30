"""The one display-only read of rule values allowed outside this module (Stage 15).

``get_values_for_display`` returns plain, frozen data objects for a fixed list of rule keys so
that a workflow can show staff the provisional guideline values next to a form. It never receives
or reads patient data and never compares anything. Its single permitted consumer is
``cmam_dhrs.modules.otp.guidance`` (enforced by tests/unit/test_clinical_rules_isolation.py).

``rule_set_in_force`` is the one definition of "the set in force"; the evaluation read
(``evaluation.py``, Stage 18) shares it so that hints and warnings always use the same set.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import or_, select

from cmam_dhrs.modules.clinical_rules.models import (
    IN_FORCE_STATUSES,
    ClinicalRuleSet,
    ClinicalRuleValue,
)


@dataclass(frozen=True)
class DisplayRuleValue:
    rule_key: str
    component_code: str | None
    value_type: str
    value: Any
    unit: str | None
    status: str
    source_reference: str
    notes: str | None


@dataclass(frozen=True)
class DisplayRuleSet:
    """The rule set in force for the component on ``on_date`` and the requested values.

    ``rule_set_code`` and ``rule_set_status`` are None when no set is in force.
    """

    rule_set_code: str | None
    rule_set_status: str | None
    values: tuple[DisplayRuleValue, ...]


async def rule_set_in_force(db, *, on_date: date):
    """The rule set in force on ``on_date``, or None.

    In force means status provisional or approved and ``on_date`` within the effective dates.
    When several families are in force, approved sets win over provisional ones, then the most
    recent ``effective_from``. Caller owns the transaction.
    """
    return await db.scalar(
        select(ClinicalRuleSet)
        .where(
            ClinicalRuleSet.status.in_(IN_FORCE_STATUSES),
            ClinicalRuleSet.effective_from <= on_date,
            or_(ClinicalRuleSet.effective_to.is_(None), ClinicalRuleSet.effective_to >= on_date),
        )
        .order_by(
            (ClinicalRuleSet.status == "approved").desc(),
            ClinicalRuleSet.effective_from.desc(),
            ClinicalRuleSet.id,
        )
        .limit(1)
    )


async def values_of(db, rule_set, component_code, rule_keys):
    """Rows of ``rule_keys`` in ``rule_set`` for ``component_code`` or all components."""
    return list(
        await db.scalars(
            select(ClinicalRuleValue)
            .where(
                ClinicalRuleValue.rule_set_id == rule_set.id,
                ClinicalRuleValue.rule_key.in_(list(rule_keys)),
                or_(
                    ClinicalRuleValue.component_code.is_(None),
                    ClinicalRuleValue.component_code == component_code,
                ),
            )
            .order_by(ClinicalRuleValue.rule_key)
        )
    )


async def get_values_for_display(db, component_code, rule_keys, *, on_date: date):
    """Values of ``rule_keys`` for ``component_code`` (or all components) from the set in force
    (see ``rule_set_in_force``). Caller owns the transaction."""
    rule_set = await rule_set_in_force(db, on_date=on_date)
    if rule_set is None:
        return DisplayRuleSet(rule_set_code=None, rule_set_status=None, values=())
    rows = await values_of(db, rule_set, component_code, rule_keys)
    order = {key: position for position, key in enumerate(rule_keys)}
    values = sorted(
        (
            DisplayRuleValue(
                rule_key=row.rule_key,
                component_code=row.component_code,
                value_type=row.value_type,
                value=row.value,
                unit=row.unit,
                status=row.status,
                source_reference=row.source_reference,
                notes=row.notes,
            )
            for row in rows
        ),
        key=lambda value: order[value.rule_key],
    )
    return DisplayRuleSet(
        rule_set_code=rule_set.code, rule_set_status=rule_set.status, values=tuple(values)
    )
