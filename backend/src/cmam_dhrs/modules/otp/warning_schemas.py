"""Schemas of the read-only weight-for-height lookup and OTP warnings (Stage 18)."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Action = Literal[
    "refer_sc",
    "home_visit",
    "investigate",
    "admission_check",
    "discharge_check",
    "record_check",
    "information",
]
Band = Literal["below_minus_3", "minus_3_to_minus_2", "at_minus_2", "above_minus_2"]


class WfhQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: Literal["male", "female"] | None = Field(
        default=None, description="The child's recorded sex. Without it no band is read."
    )
    height_length_cm: Decimal = Field(gt=0, le=300, max_digits=7, decimal_places=2)
    weight_kg: Decimal = Field(gt=0, le=200, max_digits=7, decimal_places=3)


class WfhLookup(BaseModel):
    sex: Literal["male", "female"] | None
    height_length_cm: Decimal
    weight_kg: Decimal
    rounded_height_cm: Decimal | None
    position: Literal["length", "height"] | None = Field(
        description="The position the printed table assumes for this row (the card does not "
        "record it): lying down up to 84.5 cm, standing from 85 cm."
    )
    band: Band | None
    reason: (
        Literal["sex_missing", "no_rule_value", "outside_table", "height_missing", "weight_missing"]
        | None
    )
    below_minus_3_kg: Decimal | None
    below_minus_2_kg: Decimal | None
    median_kg: Decimal | None
    table_rule_key: str | None
    rule_set_code: str | None
    rule_set_status: str | None
    source_reference: str | None
    note: str


class WarningItem(BaseModel):
    code: str
    action: Action
    message: str
    values: dict[str, Any]
    rule_keys: list[str]
    source_reference: str
    flags: dict[str, bool]


class UncheckedItem(BaseModel):
    code: str
    reason: Literal["missing_data", "not_visible", "no_rule_value"]


class NotCoveredItem(BaseModel):
    criterion: str
    source: str
    note: str | None = None


class OtpWarnings(BaseModel):
    otp_admission_id: UUID
    enrollment_status: Literal["active", "ended"]
    evaluated_on: date
    rule_set_code: str | None
    rule_set_status: str | None
    note: str
    facts: dict[str, Any] | None
    warnings: list[WarningItem]
    cannot_be_checked: list[UncheckedItem]
    checked_without_warning: list[str]
    not_covered: list[NotCoveredItem]
