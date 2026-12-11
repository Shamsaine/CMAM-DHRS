from datetime import date, datetime
from decimal import Decimal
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

from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.patients.schemas import CaregiverRelationshipView, PatientSummary
from cmam_dhrs.shared.pagination import Page

EntryCategoryCode = Literal[
    "direct_new_admission",
    "referral_from_inpatient_or_outpatient_care",
    "referral_from_other_sfp_site",
    "readmission_after_defaulting",
]
WfhStandard = Literal["who_z_score", "nchs_percent_median"]
AgeAtAdmission = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
RegistrationNumber = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
AdmissionContext = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
WeightKg = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=3)]
HeightCm = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=2)]
WfhValue = Annotated[Decimal, Field(max_digits=7, decimal_places=3)]


class StrictSfpInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Control characters are not supported")
        return value


class SfpAdmissionCreate(StrictSfpInput):
    patient_id: UUID
    service_location_id: UUID
    admission_date: date
    sfp_registration_number: RegistrationNumber | None = None
    entry_category_code: EntryCategoryCode
    age_at_admission: AgeAtAdmission | None = None
    weight_kg: WeightKg | None = None
    height_cm: HeightCm | None = None
    muac_mm: Annotated[int, Field(ge=0)] | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    community: AdmissionContext | None = None
    community_leader_name: AdmissionContext | None = None
    caregiver_relationship_id: UUID | None = None

    @model_validator(mode="after")
    def wfh_is_paired(self):
        if (self.wfh_value is None) != (self.wfh_reference_standard is None):
            raise ValueError("WFH value and reference standard must be supplied together")
        if self.wfh_reference_standard == "nchs_percent_median" and self.wfh_value < 0:
            raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpAdmissionCorrection(StrictSfpInput):
    sfp_registration_number: RegistrationNumber | None = None
    entry_category_code: EntryCategoryCode | None = None
    age_at_admission: AgeAtAdmission | None = None
    weight_kg: WeightKg | None = None
    height_cm: HeightCm | None = None
    muac_mm: Annotated[int, Field(ge=0)] | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    community: AdmissionContext | None = None
    community_leader_name: AdmissionContext | None = None
    caregiver_relationship_id: UUID | None = None

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set:
            raise ValueError("At least one admission field must be corrected")
        if "entry_category_code" in self.model_fields_set and self.entry_category_code is None:
            raise ValueError("entry_category_code cannot be null")
        if ("wfh_value" in self.model_fields_set) != (
            "wfh_reference_standard" in self.model_fields_set
        ):
            raise ValueError("Correct WFH value and reference standard together")
        if (
            self.wfh_reference_standard == "nchs_percent_median"
            and self.wfh_value is not None
            and self.wfh_value < 0
        ):
            raise ValueError("NCHS percent-of-median WFH cannot be negative")
        return self


class SfpAdmissionFilters(BaseModel):
    patient_id: UUID | None = None
    component_enrollment_id: UUID | None = None
    sfp_registration_number: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    entry_category_code: EntryCategoryCode | None = None
    service_location_id: UUID | None = None
    admission_date_from: date | None = None
    admission_date_to: date | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.admission_date_from is not None
            and self.admission_date_to is not None
            and self.admission_date_to < self.admission_date_from
        ):
            raise ValueError("admission_date_to must not precede admission_date_from")
        return self


class SfpEntryCategoryView(BaseModel):
    code: str
    label: str
    description: str | None
    sort_order: int


class SfpEntryCategoryPage(Page[SfpEntryCategoryView]):
    pass


class AdmissionEpisodeView(BaseModel):
    id: UUID
    opened_on: date
    closed_on: date | None
    status: Literal["open", "closed"]


class AdmissionEnrollmentView(BaseModel):
    id: UUID
    component_code: str
    component_name: str
    service_location: LocationView
    enrolled_on: date
    ended_on: date | None
    status: Literal["active", "ended"]


class SfpAdmissionSummary(BaseModel):
    id: UUID
    sfp_registration_number: str | None
    entry_category_code: str
    entry_category_label: str
    admission_date: date
    patient: PatientSummary
    episode: AdmissionEpisodeView
    component_enrollment: AdmissionEnrollmentView
    caregiver: CaregiverRelationshipView | None
    created_at: datetime
    updated_at: datetime
    registration_number_duplicate_warning: bool = False


class SfpAdmissionDetail(SfpAdmissionSummary):
    age_at_admission: str | None
    weight_kg: Decimal | None
    height_cm: Decimal | None
    muac_mm: int | None
    wfh_value: Decimal | None
    wfh_reference_standard: WfhStandard | None
    community: str | None
    community_leader_name: str | None
    caregiver_relationship_id: UUID | None


class SfpAdmissionPage(Page[SfpAdmissionSummary]):
    pass
