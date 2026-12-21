import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from cmam_dhrs.modules.clinical_rules.models import (
    CODE_PATTERN,
    COMPONENT_CODES,
    RULE_KEY_PATTERN,
    SET_STATUSES,
    VALUE_STATUSES,
    VALUE_TYPES,
)
from cmam_dhrs.shared.pagination import Page


def _text(max_length):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)
    ]


Code = Annotated[str, StringConstraints(pattern=CODE_PATTERN)]
RuleKey = Annotated[str, StringConstraints(pattern=RULE_KEY_PATTERN, max_length=200)]
ValueType = Literal[VALUE_TYPES]  # type: ignore[valid-type]
SetStatus = Literal[SET_STATUSES]  # type: ignore[valid-type]
ValueStatus = Literal[VALUE_STATUSES]  # type: ignore[valid-type]
ComponentCode = Literal[COMPONENT_CODES]  # type: ignore[valid-type]
DURATION_UNITS = frozenset({"minutes", "hours", "days", "weeks", "months", "years"})
OPERATORS = frozenset({"<", "<=", ">", ">=", "="})
DECIMAL_TEXT = re.compile(r"^-?\d+(\.\d+)?$")


def _number(value, label):
    """Integers, or decimals written as strings so no precision is lost; returns a Decimal."""
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise ValueError(f"{label} must be an integer or a decimal string")
    if isinstance(value, str) and not DECIMAL_TEXT.match(value):
        raise ValueError(f"{label} must be a plain decimal string such as '11.5'")
    try:
        return Decimal(value)
    except InvalidOperation as error:  # pragma: no cover - guarded by the pattern
        raise ValueError(f"{label} must be a number") from error


def validate_rule_value(value_type, value, unit):
    """Check ``value`` against the JSON shape of ``value_type`` (see docs/clinical-rules.md)."""
    if value_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("An integer value must be a JSON integer")
    elif value_type == "decimal":
        if not isinstance(value, str):
            raise ValueError("A decimal value must be a decimal string such as '11.5'")
        _number(value, "value")
    elif value_type == "boolean":
        if not isinstance(value, bool):
            raise ValueError("A boolean value must be true or false")
    elif value_type == "text":
        if not isinstance(value, str) or not value.strip() or len(value) > 4000:
            raise ValueError("A text value must be 1 to 4000 characters")
    elif value_type == "duration":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("A duration value must be a non-negative integer")
        if unit not in DURATION_UNITS:
            raise ValueError(f"A duration needs a unit: {', '.join(sorted(DURATION_UNITS))}")
    elif value_type == "comparison":
        if not isinstance(value, dict) or set(value) != {"operator", "value"}:
            raise ValueError("A comparison value must be {operator, value}")
        if value["operator"] not in OPERATORS:
            raise ValueError(f"operator must be one of {', '.join(sorted(OPERATORS))}")
        _number(value["value"], "value.value")
    elif value_type == "range":
        keys = {"min", "max", "min_inclusive", "max_inclusive"}
        if not isinstance(value, dict) or set(value) != keys:
            raise ValueError("A range value must be {min, max, min_inclusive, max_inclusive}")
        if not all(isinstance(value[key], bool) for key in ("min_inclusive", "max_inclusive")):
            raise ValueError("min_inclusive and max_inclusive must be true or false")
        low = None if value["min"] is None else _number(value["min"], "value.min")
        high = None if value["max"] is None else _number(value["max"], "value.max")
        if low is None and high is None:
            raise ValueError("A range needs at least one bound")
        if low is not None and high is not None and low > high:
            raise ValueError("A range minimum cannot exceed its maximum")
    elif value_type == "table":
        if not isinstance(value, dict) or set(value) != {"columns", "rows"}:
            raise ValueError("A table value must be {columns, rows}")
        columns, rows = value["columns"], value["rows"]
        if (
            not isinstance(columns, list)
            or not columns
            or not all(isinstance(column, str) and column.strip() for column in columns)
            or len(set(columns)) != len(columns)
        ):
            raise ValueError("Table columns must be distinct non-empty strings")
        if not isinstance(rows, list) or not rows:
            raise ValueError("A table needs at least one row")
        for row in rows:
            if not isinstance(row, list) or len(row) != len(columns):
                raise ValueError("Every table row needs one cell per column")
            if any(isinstance(cell, dict | list) for cell in row):
                raise ValueError("Table cells must be scalars")
    else:  # pragma: no cover - Literal-typed upstream
        raise ValueError("Unsupported value_type")
    if unit is not None and value_type in {"boolean", "text"}:
        raise ValueError("Boolean and text values carry no unit")


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(
            (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127 for char in value
        ):
            raise ValueError("Control characters are not supported")
        return value


class RuleValueInput(StrictInput):
    """One value. ``component_code`` null means the value applies to every component."""

    rule_key: RuleKey
    component_code: ComponentCode | None = None
    population: Code | None = None
    value_type: ValueType
    value: Any
    unit: _text(32) | None = None
    source_reference: _text(500)
    notes: _text(4000) | None = None

    @model_validator(mode="after")
    def value_matches_type(self):
        validate_rule_value(self.value_type, self.value, self.unit)
        return self


class RuleSetCreate(StrictInput):
    """A new draft set. With clone_from_rule_set_id, every value of that set is copied as draft."""

    code: Code
    family_code: Code
    name: _text(200)
    effective_from: date
    effective_to: date | None = None
    source_document: _text(500) | None = None
    source_path: _text(300) | None = None
    notes: _text(4000) | None = None
    clone_from_rule_set_id: UUID | None = None
    values: list[RuleValueInput] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def dates_and_keys(self):
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not precede effective_from")
        keys = [value.rule_key for value in self.values]
        if len(keys) != len(set(keys)):
            raise ValueError("Each rule_key may appear once in a rule set")
        return self


class RuleValuePatch(StrictInput):
    expected_updated_at: datetime
    value_type: ValueType | None = None
    value: Any = None
    unit: _text(32) | None = None
    component_code: ComponentCode | None = None
    population: Code | None = None
    source_reference: _text(500) | None = None
    notes: _text(4000) | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one field must be changed")
        for field in ("value_type", "value", "source_reference"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class VersionToken(StrictInput):
    expected_updated_at: datetime

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value


class RuleSetFilters(BaseModel):
    family_code: str | None = None
    status: SetStatus | None = None


class RuleValueFilters(BaseModel):
    # Values that apply to this component: its own values and the all-component (null) values.
    component_code: ComponentCode | None = None
    rule_key_prefix: Annotated[str, StringConstraints(max_length=200)] | None = None


class RuleValueView(BaseModel):
    id: UUID
    rule_set_id: UUID
    rule_key: str
    component_code: ComponentCode | None
    population: str | None
    value_type: ValueType
    value: Any
    unit: str | None
    status: ValueStatus
    source_reference: str
    notes: str | None
    approved_at: datetime | None
    approved_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class RuleSetSummary(BaseModel):
    id: UUID
    code: str
    family_code: str
    name: str
    status: SetStatus
    effective_from: date
    effective_to: date | None
    source_document: str | None
    source_path: str | None
    notes: str | None
    cloned_from_rule_set_id: UUID | None
    created_by_user_id: UUID | None
    approved_at: datetime | None
    approved_by_user_id: UUID | None
    retired_at: datetime | None
    retired_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class RuleSetDetail(RuleSetSummary):
    values: list[RuleValueView]


class RuleSetPage(Page[RuleSetSummary]):
    pass
