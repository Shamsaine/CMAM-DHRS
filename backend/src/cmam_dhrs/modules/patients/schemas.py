from datetime import date, datetime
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

from cmam_dhrs.modules.patients.normalization import normalize_name, normalize_phone
from cmam_dhrs.shared.datetime import utc_now

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SexCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def printable(cls, value):
        if isinstance(value, str) and any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Control characters are not supported")
        return value


class Names(StrictInput):
    first_name: Name
    middle_name: Name | None = None
    last_name: Name

    @field_validator("first_name", "middle_name", "last_name")
    @classmethod
    def bounded_normalization(cls, value):
        if value is not None and len(normalize_name(value)) > 600:
            raise ValueError("Normalized name is too long")
        return value


class CaregiverCreate(Names):
    phone_number: Phone | None = None

    @field_validator("phone_number")
    @classmethod
    def phone_syntax(cls, value):
        if value is not None:
            normalized = normalize_phone(value)
            digits = normalized.removeprefix("+")
            if not digits or not digits.isascii() or not digits.isdigit():
                raise ValueError("Phone must contain digits and optional leading plus")
        return value


class CaregiverAdd(CaregiverCreate):
    is_primary_contact: bool = False


class CaregiverPatch(CaregiverCreate):
    first_name: Name | None = None
    last_name: Name | None = None

    @model_validator(mode="after")
    def required_names(self):
        for field in self.model_fields_set & {"first_name", "last_name"}:
            if getattr(self, field) is None:
                raise ValueError("Name cannot be null")
        return self


class PatientIdentity(Names):
    sex_code: SexCode | None = None
    date_of_birth: date | None = None

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def date_only(cls, value):
        if value is not None and not (
            isinstance(value, date)
            and not isinstance(value, datetime)
            or isinstance(value, str)
            and len(value) == 10
        ):
            raise ValueError("Use an exact calendar date")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def nonfuture_date(cls, value):
        if value is not None and value > utc_now().date():
            raise ValueError("Date of birth cannot be in the future")
        return value


class PatientCreate(PatientIdentity):
    registration_location_id: UUID
    primary_caregiver: CaregiverCreate | None = None
    duplicate_review_confirmed: bool = False
    duplicate_review_note: Note | None = None


class PatientPatch(PatientIdentity):
    first_name: Name | None = None
    last_name: Name | None = None

    @model_validator(mode="after")
    def required_names(self):
        for field in self.model_fields_set & {"first_name", "last_name"}:
            if getattr(self, field) is None:
                raise ValueError("Name cannot be null")
        return self


class DuplicateCheck(PatientIdentity):
    registration_location_id: UUID
    caregiver: CaregiverCreate | None = None


class LinkExisting(StrictInput):
    caregiver_id: UUID
    is_primary_contact: bool = False


class EndRelationship(StrictInput):
    reason: Note


class PatientFilters(BaseModel):
    q: str | None = Field(None, min_length=1, max_length=200)
    first_name: str | None = Field(None, min_length=1, max_length=100)
    last_name: str | None = Field(None, min_length=1, max_length=100)
    sex_code: SexCode | None = None
    date_of_birth: date | None = None
    registration_location_id: UUID | None = None


class SexView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    label: str


class RegistrationLocationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    type: str
    name: str
    code: str | None


class PatientSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    first_name: str
    middle_name: str | None
    last_name: str
    sex: SexView | None
    date_of_birth: date | None
    registration_location: RegistrationLocationView
    created_at: datetime


class CaregiverView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    first_name: str
    middle_name: str | None
    last_name: str
    phone_number: str | None
    created_at: datetime
    updated_at: datetime


class CaregiverRelationshipView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    caregiver: CaregiverView
    is_primary_contact: bool
    linked_at: datetime
    linked_by_user_id: UUID
    ended_at: datetime | None
    ended_by_user_id: UUID | None
    end_reason: str | None


class PatientDetail(PatientSummary):
    registered_by_user_id: UUID
    updated_at: datetime
    caregivers: list[CaregiverRelationshipView]
    caregivers_has_more: bool = False


class DuplicateCandidate(BaseModel):
    patient: PatientSummary
    match_level: Literal["strong", "possible"]
    reasons: list[str]


class DuplicateResult(BaseModel):
    candidates: list[DuplicateCandidate]
    has_more: bool = False
