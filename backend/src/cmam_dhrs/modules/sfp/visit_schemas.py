from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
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

WfhStandard = Literal["who_z_score", "nchs_percent_median"]
WeightKg = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=3)]
HeightCm = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=2)]
WfhValue = Annotated[Decimal, Field(max_digits=7, decimal_places=3)]
Remarks = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class StrictVisitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Control characters are not supported")
        return value

    @field_validator("weight_kg", "height_cm", "wfh_value", mode="before", check_fields=False)
    @classmethod
    def reject_nonfinite_decimal(cls, value):
        if value is None:
            return value
        try:
            numeric = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return value
        if not numeric.is_finite():
            raise ValueError("Measurement must be a finite number")
        return value


class SfpFollowUpVisitCreate(StrictVisitInput):
    visit_date: date
    weight_kg: WeightKg | None = None
    height_cm: HeightCm | None = None
    muac_mm: Annotated[int, Field(ge=0)] | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    remarks: Remarks | None = None

    @model_validator(mode="after")
    def wfh_is_paired_and_valid(self):
        if (self.wfh_value is None) != (self.wfh_reference_standard is None):
            raise ValueError("WFH value and reference standard must be supplied together")
        if self.wfh_reference_standard == "nchs_percent_median" and self.wfh_value < 0:
            raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpFollowUpVisitCorrection(StrictVisitInput):
    expected_updated_at: datetime
    visit_date: date | None = None
    weight_kg: WeightKg | None = None
    height_cm: HeightCm | None = None
    muac_mm: Annotated[int, Field(ge=0)] | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    remarks: Remarks | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        editable = self.model_fields_set - {"expected_updated_at"}
        if not editable:
            raise ValueError("At least one visit field must be corrected")
        if "visit_date" in self.model_fields_set and self.visit_date is None:
            raise ValueError("visit_date cannot be null")
        if ("wfh_value" in self.model_fields_set) != (
            "wfh_reference_standard" in self.model_fields_set
        ):
            raise ValueError("Correct WFH value and reference standard together")
        if self.wfh_reference_standard == "nchs_percent_median" and self.wfh_value is not None:
            if self.wfh_value < 0:
                raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpFollowUpVisitFilters(BaseModel):
    visit_date_from: date | None = None
    visit_date_to: date | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.visit_date_from is not None
            and self.visit_date_to is not None
            and self.visit_date_to < self.visit_date_from
        ):
            raise ValueError("visit_date_to must not precede visit_date_from")
        return self


class SfpFollowUpVisitView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sfp_admission_id: UUID
    visit_date: date
    weight_kg: Decimal | None
    height_cm: Decimal | None
    muac_mm: int | None
    wfh_value: Decimal | None
    wfh_reference_standard: WfhStandard | None
    remarks: str | None
    created_at: datetime
    updated_at: datetime


class SfpFollowUpVisitDetail(SfpFollowUpVisitView):
    admission: SfpAdmissionDetail


class SfpFollowUpVisitPage(Page[SfpFollowUpVisitView]):
    admission: SfpAdmissionDetail
