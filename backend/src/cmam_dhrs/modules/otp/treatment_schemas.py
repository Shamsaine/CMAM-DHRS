from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, field_validator, model_validator

from cmam_dhrs.modules.otp.schemas import OtpAdmissionDetail, ReferenceChoice, ReferenceCode, _text
from cmam_dhrs.modules.otp.visit_schemas import StrictVisitInput
from cmam_dhrs.shared.pagination import Page


class OtpTreatmentFields(StrictVisitInput):
    timing_code: ReferenceCode | None = None
    # Written as on the card; never parsed, calculated or checked (Stage 17).
    dosage_as_recorded: _text(200) | None = None
    # Required for medication "other"; rejected for every other medication.
    drug_name: _text(200) | None = None
    otp_follow_up_visit_id: UUID | None = None


class OtpTreatmentCreate(OtpTreatmentFields):
    medication_code: ReferenceCode
    given_on: date


class OtpTreatmentCorrection(OtpTreatmentFields):
    expected_updated_at: datetime
    medication_code: ReferenceCode | None = None
    given_on: date | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one treatment field must be corrected")
        for field in ("medication_code", "given_on"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class OtpTreatmentFilters(BaseModel):
    given_on_from: date | None = None
    given_on_to: date | None = None
    medication_code: str | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.given_on_from is not None
            and self.given_on_to is not None
            and self.given_on_to < self.given_on_from
        ):
            raise ValueError("given_on_to must not precede given_on_from")
        return self


class OtpTreatmentView(BaseModel):
    id: UUID
    otp_admission_id: UUID
    form_version: str
    medication: ReferenceChoice
    timing: ReferenceChoice | None
    given_on: date
    dosage_as_recorded: str | None
    drug_name: str | None
    otp_follow_up_visit_id: UUID | None
    created_at: datetime
    updated_at: datetime


class OtpTreatmentDetail(OtpTreatmentView):
    admission: OtpAdmissionDetail


class OtpTreatmentPage(Page[OtpTreatmentView]):
    admission: OtpAdmissionDetail
    # False when HIV-sensitive records (ART, cotrimoxazole prophylaxis) were left out.
    hiv_status_visible: bool
