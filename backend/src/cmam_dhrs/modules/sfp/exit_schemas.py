from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cmam_dhrs.modules.sfp.schemas import SfpAdmissionDetail

WfhStandard = Literal["who_z_score", "nchs_percent_median"]
WeightKg = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=3)]
HeightCm = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=2)]
WfhValue = Annotated[Decimal, Field(max_digits=7, decimal_places=3)]
LengthOfStayDays = Annotated[int, Field(ge=0, strict=True)]
ExitCategoryCode = Annotated[str, Field(min_length=1, max_length=100)]


class StrictExitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Control characters are not supported")
        return value

    @field_validator(
        "discharge_weight_kg",
        "discharge_height_cm",
        "discharge_wfh_value",
        mode="before",
        check_fields=False,
    )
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


class SfpExitCreate(StrictExitInput):
    exit_category_code: ExitCategoryCode
    exit_date: date
    discharge_weight_kg: WeightKg | None = None
    discharge_height_cm: HeightCm | None = None
    discharge_muac_mm: Annotated[int, Field(ge=0, strict=True)] | None = None
    discharge_wfh_value: WfhValue | None = None
    discharge_wfh_reference_standard: WfhStandard | None = None
    length_of_stay_days: LengthOfStayDays | None = None

    @model_validator(mode="after")
    def wfh_is_paired_and_valid(self):
        if (self.discharge_wfh_value is None) != (self.discharge_wfh_reference_standard is None):
            raise ValueError("WFH value and reference standard must be supplied together")
        if (
            self.discharge_wfh_reference_standard == "nchs_percent_median"
            and self.discharge_wfh_value < 0
        ):
            raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpExitCorrection(StrictExitInput):
    expected_updated_at: datetime
    exit_category_code: ExitCategoryCode | None = None
    exit_date: date | None = None
    discharge_weight_kg: WeightKg | None = None
    discharge_height_cm: HeightCm | None = None
    discharge_muac_mm: Annotated[int, Field(ge=0, strict=True)] | None = None
    discharge_wfh_value: WfhValue | None = None
    discharge_wfh_reference_standard: WfhStandard | None = None
    length_of_stay_days: LengthOfStayDays | None = None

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
            raise ValueError("At least one exit field must be corrected")
        for field in ("exit_category_code", "exit_date"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if ("discharge_wfh_value" in self.model_fields_set) != (
            "discharge_wfh_reference_standard" in self.model_fields_set
        ):
            raise ValueError("Correct WFH value and reference standard together")
        if (
            self.discharge_wfh_reference_standard == "nchs_percent_median"
            and self.discharge_wfh_value is not None
            and self.discharge_wfh_value < 0
        ):
            raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpExitView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sfp_admission_id: UUID
    exit_category_code: str
    exit_category_label: str
    exit_date: date
    discharge_weight_kg: Decimal | None
    discharge_height_cm: Decimal | None
    discharge_muac_mm: int | None
    discharge_wfh_value: Decimal | None
    discharge_wfh_reference_standard: WfhStandard | None
    length_of_stay_days: int | None
    created_at: datetime
    updated_at: datetime


class SfpExitDetail(SfpExitView):
    admission: SfpAdmissionDetail
