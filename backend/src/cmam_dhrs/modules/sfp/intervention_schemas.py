from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

from cmam_dhrs.modules.sfp.schemas import SfpAdmissionDetail
from cmam_dhrs.shared.pagination import Page

InterventionCode = Literal["vitamin_a", "mebendazole", "measles_vaccination", "epi_update", "other"]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class StrictInterventionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Control characters are not supported")
        return value


class SfpInterventionCreate(StrictInterventionInput):
    intervention_type_code: InterventionCode
    occurred_on: date
    other_description: Description | None = None

    @model_validator(mode="after")
    def description_matches_type(self):
        if self.intervention_type_code == "other" and self.other_description is None:
            raise ValueError("other_description is required for the other category")
        if self.intervention_type_code != "other" and self.other_description is not None:
            raise ValueError("other_description is only valid for the other category")
        return self


class SfpInterventionCorrection(StrictInterventionInput):
    expected_updated_at: datetime
    intervention_type_code: InterventionCode | None = None
    occurred_on: date | None = None
    other_description: Description | None = None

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
            raise ValueError("At least one intervention field must be corrected")
        if any(getattr(self, field) is None for field in editable if field != "other_description"):
            raise ValueError("Intervention correction fields cannot be null")
        return self


class SfpInterventionFilters(BaseModel):
    occurred_on_from: date | None = None
    occurred_on_to: date | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.occurred_on_from is not None
            and self.occurred_on_to is not None
            and self.occurred_on_to < self.occurred_on_from
        ):
            raise ValueError("occurred_on_to must not precede occurred_on_from")
        return self


class SfpInterventionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sfp_admission_id: UUID
    intervention_type_code: str
    intervention_type_label: str
    occurred_on: date
    other_description: str | None
    created_at: datetime
    updated_at: datetime


class SfpInterventionDetail(SfpInterventionView):
    admission: SfpAdmissionDetail


class SfpInterventionPage(Page[SfpInterventionView]):
    admission: SfpAdmissionDetail
