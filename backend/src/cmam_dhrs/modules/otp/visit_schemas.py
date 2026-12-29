from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cmam_dhrs.modules.otp.schemas import (
    HeightLengthCm,
    MuacMm,
    OtpAdmissionDetail,
    ReferenceChoice,
    ReferenceCode,
    WeightKg,
    WfhStandard,
    WfhValue,
    _text,
    check_wfh_pair,
)
from cmam_dhrs.shared.pagination import Page

NonNegativeInt = Annotated[int, Field(ge=0, strict=True)]
PositiveInt = Annotated[int, Field(ge=1, strict=True)]
TemperatureC = Annotated[Decimal, Field(ge=0, max_digits=4, decimal_places=1)]
VISIT_DECIMAL_FIELDS = ("weight_kg", "height_length_cm", "temperature_c", "wfh_value")
VISIT_REFERENCE_FIELDS = ("bilateral_pitting_oedema_code", "rutf_test_code", "visit_outcome_code")


class StrictVisitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        # Free-text medication may contain line breaks; nothing else is allowed.
        if isinstance(value, str) and any(
            (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127 for char in value
        ):
            raise ValueError("Control characters are not supported")
        return value

    @field_validator(*VISIT_DECIMAL_FIELDS, mode="before", check_fields=False)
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


class OtpVisitFields(StrictVisitInput):
    # Nigerian column label (Visits: ADM = 1, then 2 ... 12): optional, unbounded, not unique.
    visit_number: PositiveInt | None = None
    bilateral_pitting_oedema_code: ReferenceCode | None = None
    muac_mm: MuacMm | None = None
    weight_kg: WeightKg | None = None
    weight_loss: bool | None = None
    no_weight_change: bool | None = None
    height_length_cm: HeightLengthCm | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    diarrhoea_days: NonNegativeInt | None = None
    vomiting_days: NonNegativeInt | None = None
    fever_days: NonNegativeInt | None = None
    cough_days: NonNegativeInt | None = None
    temperature_c: TemperatureC | None = None
    respiratory_rate_per_min: NonNegativeInt | None = None
    dehydrated: bool | None = None
    palmar_pallor_anaemia: bool | None = None
    superficial_infection: bool | None = None
    rutf_test_code: ReferenceCode | None = None
    action_medication_required: bool | None = None
    action_medication_details: _text(500) | None = None
    rutf_sachets_dispensed: NonNegativeInt | None = None
    examiner_name: _text(200) | None = None
    visit_outcome_code: ReferenceCode | None = None


class OtpVisitCreate(OtpVisitFields):
    visit_date: date

    @model_validator(mode="after")
    def wfh_pair(self):
        check_wfh_pair(self, partial=False)
        return self


class OtpVisitCorrection(OtpVisitFields):
    expected_updated_at: datetime
    visit_date: date | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one visit field must be corrected")
        if "visit_date" in self.model_fields_set and self.visit_date is None:
            raise ValueError("visit_date cannot be null")
        check_wfh_pair(self, partial=True)
        return self


class OtpVisitFilters(BaseModel):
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


class OtpVisitView(BaseModel):
    id: UUID
    otp_admission_id: UUID
    form_version: str
    visit_date: date
    visit_number: int | None
    bilateral_pitting_oedema: ReferenceChoice | None
    muac_mm: int | None
    weight_kg: Decimal | None
    weight_loss: bool | None
    no_weight_change: bool | None
    height_length_cm: Decimal | None
    wfh_value: Decimal | None
    wfh_reference_standard: WfhStandard | None
    diarrhoea_days: int | None
    vomiting_days: int | None
    fever_days: int | None
    cough_days: int | None
    temperature_c: Decimal | None
    respiratory_rate_per_min: int | None
    dehydrated: bool | None
    palmar_pallor_anaemia: bool | None
    superficial_infection: bool | None
    rutf_test: ReferenceChoice | None
    action_medication_required: bool | None
    action_medication_details: str | None
    rutf_sachets_dispensed: int | None
    examiner_name: str | None
    visit_outcome: ReferenceChoice | None
    created_at: datetime
    updated_at: datetime


class OtpVisitDetail(OtpVisitView):
    admission: OtpAdmissionDetail


class OtpVisitPage(Page[OtpVisitView]):
    admission: OtpAdmissionDetail


class OtpAbsenceCreate(StrictVisitInput):
    """One "absent" column of the OTP card (Annex 6 legend "A= absent"), recorded by staff."""

    absence_date: date
    visit_number: PositiveInt | None = None


class OtpAttendanceFacts(BaseModel):
    """Plain facts computed on read (Stage 17, P21-P22); never compared with a rule value.

    A count of 0 does not mean that the child attended: a missed session that nobody recorded
    is not counted, but ``last_attended_on`` stays old.
    """

    last_attended_on: date
    # Null when the OTP enrollment has ended.
    days_since_last_attended: int | None
    recorded_consecutive_absences: int
    last_recorded_absence_on: date | None
    enrollment_status: Literal["active", "ended"]


class OtpAttendance(OtpAttendanceFacts):
    otp_admission_id: UUID
    admission_date: date


class OtpAbsenceRecorded(BaseModel):
    visit: OtpVisitDetail
    attendance: OtpAttendanceFacts
