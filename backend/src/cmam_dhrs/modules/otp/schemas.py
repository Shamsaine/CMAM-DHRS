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

from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.patients.schemas import PatientSummary
from cmam_dhrs.shared.pagination import Page


def _text(max_length):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)
    ]


ReferenceCode = _text(100)
RegistrationNumber = _text(100)
PersonName = _text(200)
AgeMonths = Annotated[int, Field(ge=0, strict=True)]
Hours = Annotated[Decimal, Field(ge=0, max_digits=5, decimal_places=2)]
MuacMm = Annotated[int, Field(ge=0, strict=True)]
WfhValue = Annotated[Decimal, Field(max_digits=7, decimal_places=3)]
WfhStandard = Literal["who_z_score", "nchs_percent_median"]
# Responses and filters: the only recordable version since Stage 15 (D6). Create requests take
# any short string and the service answers 400 OTP_FORM_VERSION_INVALID for anything else.
FormVersion = Literal["ng_fmoh_2010_annex6_otp_card"]
FormVersionInput = _text(64)
WeightKg = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=3)]
HeightLengthCm = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=2)]
DECIMAL_FIELDS = ("distance_to_home_hours", "weight_kg", "height_length_cm", "wfh_value")
REFERENCE_FIELDS = (
    "referral_source_code",
    "bilateral_pitting_oedema_code",
    "entry_category_code",
    "entry_subtype_code",
)
CRITERION_FLAGS = (
    "admission_criterion_oedema",
    "admission_criterion_muac",
    "admission_criterion_wfh",
)


class StrictOtpInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        # Free-text additional information may contain line breaks; nothing else is allowed.
        if isinstance(value, str) and any(
            (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127 for char in value
        ):
            raise ValueError("Control characters are not supported")
        return value

    @field_validator(*DECIMAL_FIELDS, mode="before", check_fields=False)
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


class OtpAdmissionFields(StrictOtpInput):
    otp_registration_number: RegistrationNumber | None = None
    age_months: AgeMonths | None = None
    distance_to_home_hours: Hours | None = None
    referral_source_code: ReferenceCode | None = None
    bilateral_pitting_oedema_code: ReferenceCode | None = None
    muac_mm: MuacMm | None = None
    weight_kg: WeightKg | None = None
    height_length_cm: HeightLengthCm | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    admission_criterion_oedema: bool = False
    admission_criterion_muac: bool = False
    admission_criterion_wfh: bool = False
    card_readmission: bool | None = None
    card_relapse: bool | None = None
    card_defaulter: bool | None = None
    entry_category_code: ReferenceCode | None = None
    entry_subtype_code: ReferenceCode | None = None
    community_health_worker_name: PersonName | None = None
    # Readmission link (Stage 15): an earlier OTP admission of the same Patient with an exit.
    previous_otp_admission_id: UUID | None = None


def check_wfh_pair(model, *, partial):
    """SFP pattern: a WFH value needs its reference standard; NCHS % median is non-negative."""
    if partial:
        if ("wfh_value" in model.model_fields_set) != (
            "wfh_reference_standard" in model.model_fields_set
        ):
            raise ValueError("wfh_value and wfh_reference_standard are corrected together")
    if (model.wfh_value is None) != (model.wfh_reference_standard is None):
        raise ValueError("wfh_value and wfh_reference_standard must be given together")
    if (
        model.wfh_reference_standard == "nchs_percent_median"
        and model.wfh_value is not None
        and model.wfh_value < 0
    ):
        raise ValueError("An NCHS percentage of the median cannot be negative")


class OtpAdmissionCreate(OtpAdmissionFields):
    patient_id: UUID
    service_location_id: UUID
    admission_date: date
    # Optional; defaults to the Nigerian card, the only valid version (Stage 15, D6).
    form_version: FormVersionInput = "ng_fmoh_2010_annex6_otp_card"

    @model_validator(mode="after")
    def wfh_pair(self):
        check_wfh_pair(self, partial=False)
        return self


class OtpAdmissionCorrection(OtpAdmissionFields):
    expected_updated_at: datetime
    admission_criterion_oedema: bool | None = None
    admission_criterion_muac: bool | None = None
    admission_criterion_wfh: bool | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one admission field must be corrected")
        for field in CRITERION_FLAGS:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        check_wfh_pair(self, partial=True)
        return self


class OtpAdmissionFilters(BaseModel):
    patient_id: UUID | None = None
    component_enrollment_id: UUID | None = None
    otp_registration_number: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    service_location_id: UUID | None = None
    admission_date_from: date | None = None
    admission_date_to: date | None = None
    form_version: FormVersion | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.admission_date_from is not None
            and self.admission_date_to is not None
            and self.admission_date_to < self.admission_date_from
        ):
            raise ValueError("admission_date_to must not precede admission_date_from")
        return self


class ReferenceChoice(BaseModel):
    code: str
    label: str


class OtpEpisodeView(BaseModel):
    id: UUID
    opened_on: date
    closed_on: date | None
    status: Literal["open", "closed"]


class OtpEnrollmentView(BaseModel):
    id: UUID
    component_code: str
    component_name: str
    service_location: LocationView
    enrolled_on: date
    ended_on: date | None
    status: Literal["active", "ended"]


class OtpAdmissionSummary(BaseModel):
    id: UUID
    form_version: FormVersion
    otp_registration_number: str | None
    admission_date: date
    patient: PatientSummary
    episode: OtpEpisodeView
    component_enrollment: OtpEnrollmentView
    created_at: datetime
    updated_at: datetime


class OtpAdmissionDetail(OtpAdmissionSummary):
    # Forbid extra keys so a payload carrying the gated exit summary never matches this model.
    model_config = ConfigDict(extra="forbid")

    age_months: int | None
    distance_to_home_hours: Decimal | None
    referral_source: ReferenceChoice | None
    bilateral_pitting_oedema: ReferenceChoice | None
    muac_mm: int | None
    weight_kg: Decimal | None
    height_length_cm: Decimal | None
    wfh_value: Decimal | None
    wfh_reference_standard: WfhStandard | None
    admission_criterion_oedema: bool
    admission_criterion_muac: bool
    admission_criterion_wfh: bool
    card_readmission: bool | None
    card_relapse: bool | None
    card_defaulter: bool | None
    entry_category: ReferenceChoice | None
    entry_subtype: ReferenceChoice | None
    community_health_worker_name: str | None
    previous_otp_admission_id: UUID | None


class OtpExitSummary(BaseModel):
    """Exit summary on the admission detail, only for holders of otp.exits.read."""

    id: UUID
    exit_category_code: str
    exit_category_label: str
    exit_date: date


class OtpAdmissionDetailWithExit(OtpAdmissionDetail):
    """Admission detail with its exit summary (null while the admission has no exit)."""

    exit: OtpExitSummary | None


class OtpTransferOutSummary(BaseModel):
    """A transfer that left from this admission (Stage 16), only for holders of transfers.read."""

    id: UUID
    status: str
    transfer_date: date
    to_component_code: str


class OtpTransferFields(BaseModel):
    inbound_transfer_id: UUID | None
    transfers_out: list[OtpTransferOutSummary]


class OtpAdmissionDetailWithTransfers(OtpAdmissionDetail, OtpTransferFields):
    """Admission detail with its transfer links (caller holds transfers.read at the site)."""


class OtpAdmissionDetailWithExitAndTransfers(OtpAdmissionDetailWithExit, OtpTransferFields):
    """Admission detail with its exit summary and its transfer links."""


OtpAdmissionResponse = (
    OtpAdmissionDetailWithExitAndTransfers
    | OtpAdmissionDetailWithExit
    | OtpAdmissionDetailWithTransfers
    | OtpAdmissionDetail
)


class OtpAdmissionPage(Page[OtpAdmissionSummary]):
    pass
