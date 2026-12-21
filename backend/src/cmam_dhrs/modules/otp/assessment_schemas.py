from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from cmam_dhrs.modules.otp.schemas import OtpAdmissionDetail, ReferenceChoice, ReferenceCode, _text
from cmam_dhrs.modules.otp.visit_schemas import NonNegativeInt, StrictVisitInput, TemperatureC

ASSESSMENT_REFERENCE_FIELDS = (
    "stools_per_day_code",
    "appetite_code",
    "respiration_rate_band_code",
    "conjunctivae_palmar_coloration_code",
    "eyes_code",
    "dehydration_code",
    "consciousness_code",
    "extremities_code",
    "ears_code",
    "mouth_code",
    "lymph_nodes_code",
    "skin_changes_code",
    "paracheck_code",
    "hiv_test_result_code",
)


class OtpAssessmentFields(StrictVisitInput):
    """Nigerian OTP card page 1: history, physical examination, immunisation and HIV/TB.

    Every field is optional; nothing is derived, scored or checked against clinical rules.
    """

    # History
    diarrhoea: bool | None = None
    stools_per_day_code: ReferenceCode | None = None
    vomiting: bool | None = None
    passing_urine: bool | None = None
    cough: bool | None = None
    oedema_duration_as_recorded: _text(100) | None = None
    appetite_code: ReferenceCode | None = None
    breastfeeding: bool | None = None
    reported_problems: _text(1000) | None = None
    # Physical examination
    respiration_rate_per_min: NonNegativeInt | None = None
    respiration_rate_band_code: ReferenceCode | None = None
    chest_indrawing: bool | None = None
    temperature_c: TemperatureC | None = None
    conjunctivae_palmar_coloration_code: ReferenceCode | None = None
    eyes_code: ReferenceCode | None = None
    thirsty: bool | None = None
    dehydration_code: ReferenceCode | None = None
    consciousness_code: ReferenceCode | None = None
    extremities_code: ReferenceCode | None = None
    ears_code: ReferenceCode | None = None
    mouth_code: ReferenceCode | None = None
    lymph_nodes_code: ReferenceCode | None = None
    disability: bool | None = None
    skin_changes_code: ReferenceCode | None = None
    paracheck_code: ReferenceCode | None = None
    # Immunisation
    measles_given: bool | None = None
    fully_immunised: bool | None = None
    # HIV/TB (HIV fields need otp.hiv_status.read)
    hiv_test_date: date | None = None
    hiv_test_result_code: ReferenceCode | None = None
    on_art: bool | None = None
    on_tb_therapy: bool | None = None
    on_cotrimoxazole_prophylaxis: bool | None = None


class OtpAssessmentCreate(OtpAssessmentFields):
    pass


class OtpAssessmentCorrection(OtpAssessmentFields):
    expected_updated_at: datetime

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one assessment field must be corrected")
        return self


class OtpAssessmentView(BaseModel):
    """Assessment without HIV fields: returned when the reader lacks otp.hiv_status.read.

    ``extra="forbid"`` keeps a payload that carries HIV keys from ever matching this model.
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID
    otp_admission_id: UUID
    form_version: str
    hiv_status_visible: bool
    diarrhoea: bool | None
    stools_per_day: ReferenceChoice | None
    vomiting: bool | None
    passing_urine: bool | None
    cough: bool | None
    oedema_duration_as_recorded: str | None
    appetite: ReferenceChoice | None
    breastfeeding: bool | None
    reported_problems: str | None
    respiration_rate_per_min: int | None
    respiration_rate_band: ReferenceChoice | None
    chest_indrawing: bool | None
    temperature_c: Decimal | None
    conjunctivae_palmar_coloration: ReferenceChoice | None
    eyes: ReferenceChoice | None
    thirsty: bool | None
    dehydration: ReferenceChoice | None
    consciousness: ReferenceChoice | None
    extremities: ReferenceChoice | None
    ears: ReferenceChoice | None
    mouth: ReferenceChoice | None
    lymph_nodes: ReferenceChoice | None
    disability: bool | None
    skin_changes: ReferenceChoice | None
    paracheck: ReferenceChoice | None
    measles_given: bool | None
    fully_immunised: bool | None
    on_tb_therapy: bool | None
    created_at: datetime
    updated_at: datetime
    admission: OtpAdmissionDetail


class OtpAssessmentViewWithHiv(OtpAssessmentView):
    """Assessment including the HIV fields (reader holds otp.hiv_status.read at the site)."""

    hiv_test_date: date | None
    hiv_test_result: ReferenceChoice | None
    on_art: bool | None
    on_cotrimoxazole_prophylaxis: bool | None


OtpAssessmentResponse = OtpAssessmentViewWithHiv | OtpAssessmentView
