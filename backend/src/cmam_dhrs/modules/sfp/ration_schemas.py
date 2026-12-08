from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from cmam_dhrs.modules.sfp.schemas import SfpAdmissionDetail
from cmam_dhrs.shared.pagination import Page

RationType = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
QuantityUnit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]


class StrictRationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Control characters are not supported")
        return value

    @field_validator("quantity", mode="before", check_fields=False)
    @classmethod
    def reject_nonfinite_quantity(cls, value):
        if value is None:
            return value
        try:
            numeric = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return value
        if not numeric.is_finite():
            raise ValueError("Quantity must be a finite number")
        return value


class SfpRationIssueCreate(StrictRationInput):
    distribution_date: date
    ration_type: RationType
    quantity: Quantity
    quantity_unit: QuantityUnit


class SfpRationIssueCorrection(StrictRationInput):
    expected_updated_at: datetime
    distribution_date: date | None = None
    ration_type: RationType | None = None
    quantity: Quantity | None = None
    quantity_unit: QuantityUnit | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        editable = self.model_fields_set - {"expected_updated_at"}
        if not editable:
            raise ValueError("At least one ration issue field must be corrected")
        if any(getattr(self, field) is None for field in editable):
            raise ValueError("Ration issue correction fields cannot be null")
        return self


class SfpRationIssueFilters(BaseModel):
    distribution_date_from: date | None = None
    distribution_date_to: date | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.distribution_date_from is not None
            and self.distribution_date_to is not None
            and self.distribution_date_to < self.distribution_date_from
        ):
            raise ValueError("distribution_date_to must not precede distribution_date_from")
        return self


class SfpRationIssueView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sfp_admission_id: UUID
    distribution_date: date
    ration_type: str
    quantity: Decimal
    quantity_unit: str
    created_at: datetime
    updated_at: datetime


class SfpRationIssueDetail(SfpRationIssueView):
    admission: SfpAdmissionDetail


class SfpRationIssuePage(Page[SfpRationIssueView]):
    admission: SfpAdmissionDetail
