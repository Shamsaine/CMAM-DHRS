"""Transfer request and response schemas (Stage 16).

Requests are strict (extra="forbid"). Responses never carry caregiver details, visits,
assessments, the exit category, earlier Episodes, ids that open hidden records, or HIV data.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from cmam_dhrs.modules.otp.schemas import (
    FormVersionInput,
    HeightLengthCm,
    MuacMm,
    OtpAdmissionDetail,
    OtpAdmissionFields,
    ReferenceChoice,
    StrictOtpInput,
    WeightKg,
    WfhStandard,
    WfhValue,
    check_wfh_pair,
)
from cmam_dhrs.shared.pagination import Page


def _text(max_length):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)
    ]


ReferenceCode = _text(100)
FacilityName = _text(200)
LongText = _text(1000)
ShortText = _text(500)
ReasonCodes = Annotated[list[ReferenceCode], Field(max_length=5)]
TargetComponent = Literal["inpatient_care", "outpatient_care"]
Status = Literal["pending", "not_arrived", "arrived", "died_in_transit", "cancelled", "refused"]
CONDITION_FIELDS = (
    "weight_kg",
    "height_length_cm",
    "muac_mm",
    "wfh_value",
    "wfh_reference_standard",
)
TEXT_FIELDS = (
    "treatment_given_as_recorded",
    "comments_as_recorded",
    "transport_as_recorded",
    "other_reason_as_recorded",
)


def _unique_codes(codes):
    if codes is not None and len(set(codes)) != len(codes):
        raise ValueError("reason_codes must not repeat a code")
    return codes


def _one_destination(model, *, optional):
    given = [
        model.destination_location_id is not None,
        model.destination_name_as_recorded is not None,
    ]
    if all(given):
        raise ValueError("Give destination_location_id or destination_name_as_recorded, not both")
    if not optional and not any(given):
        raise ValueError("Give destination_location_id or destination_name_as_recorded")


class TransferFormFields(StrictOtpInput):
    """Annex 11 / Annex 17 content and the condition of the child on the day of transfer."""

    reason_codes: ReasonCodes = []
    other_reason_as_recorded: ShortText | None = None
    weight_kg: WeightKg | None = None
    height_length_cm: HeightLengthCm | None = None
    muac_mm: MuacMm | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    oedema_code: ReferenceCode | None = None
    appetite_test_code: ReferenceCode | None = None
    treatment_given_as_recorded: LongText | None = None
    comments_as_recorded: LongText | None = None
    transport_as_recorded: ShortText | None = None
    receiving_facility_called: bool | None = None

    @field_validator("reason_codes")
    @classmethod
    def unique_codes(cls, value):
        return _unique_codes(value)


class OtpTransferCreate(TransferFormFields):
    """Transfer from an OTP admission to the SC or to another OTP."""

    to_component_code: TargetComponent
    destination_location_id: UUID | None = None
    destination_name_as_recorded: FacilityName | None = None
    transfer_date: date
    follow_up_visit_id: UUID | None = None

    @model_validator(mode="after")
    def consistent(self):
        _one_destination(self, optional=False)
        check_wfh_pair(self, partial=False)
        return self


class TransferRefusalCreate(TransferFormFields):
    """REFUSAL-OF-TRANSFER (2010 p.46): the caregiver declined referral to the SC."""

    transfer_date: date = Field(description="The referral date.")
    destination_location_id: UUID | None = None
    destination_name_as_recorded: FacilityName | None = None
    refusal_reason_as_recorded: ShortText | None = None
    follow_up_visit_id: UUID | None = None

    @model_validator(mode="after")
    def consistent(self):
        _one_destination(self, optional=True)
        check_wfh_pair(self, partial=False)
        return self


class ReturnToOtpCreate(TransferFormFields):
    """Transfer from the SC back to an OTP (Table 5.2, p.52; 2016 6.1, p.75)."""

    destination_location_id: UUID | None = None
    destination_name_as_recorded: FacilityName | None = None
    transfer_date: date

    @model_validator(mode="after")
    def consistent(self):
        _one_destination(self, optional=False)
        check_wfh_pair(self, partial=False)
        return self


class InboundOtpAdmissionCreate(OtpAdmissionFields):
    """The ordinary OTP admission body; Patient and OTP Site come from the transfer."""

    admission_date: date
    form_version: FormVersionInput = "ng_fmoh_2010_annex6_otp_card"

    @model_validator(mode="after")
    def wfh_pair(self):
        check_wfh_pair(self, partial=False)
        return self


class ArrivalRecord(StrictOtpInput):
    arrived_on: date


class NotArrivedRecord(StrictOtpInput):
    recorded_on: date | None = None


class DeathInTransitRecord(StrictOtpInput):
    died_on: date
    cause_of_death_as_recorded: ShortText | None = None


class CancellationRecord(StrictOtpInput):
    cancelled_on: date
    cancellation_reason_as_recorded: ShortText


class TransferCorrection(StrictOtpInput):
    expected_updated_at: datetime
    transfer_date: date | None = None
    reason_codes: ReasonCodes | None = None
    other_reason_as_recorded: ShortText | None = None
    weight_kg: WeightKg | None = None
    height_length_cm: HeightLengthCm | None = None
    muac_mm: MuacMm | None = None
    wfh_value: WfhValue | None = None
    wfh_reference_standard: WfhStandard | None = None
    oedema_code: ReferenceCode | None = None
    appetite_test_code: ReferenceCode | None = None
    treatment_given_as_recorded: LongText | None = None
    comments_as_recorded: LongText | None = None
    transport_as_recorded: ShortText | None = None
    receiving_facility_called: bool | None = None
    refusal_reason_as_recorded: ShortText | None = None
    cancellation_reason_as_recorded: ShortText | None = None
    follow_up_visit_id: UUID | None = None
    destination_location_id: UUID | None = None
    destination_name_as_recorded: FacilityName | None = None
    outcome_date: date | None = None
    died_on: date | None = None

    @field_validator("reason_codes")
    @classmethod
    def unique_codes(cls, value):
        return _unique_codes(value)

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def bounded(self):
        fields = self.model_fields_set - {"expected_updated_at"}
        if not fields:
            raise ValueError("At least one transfer field must be corrected")
        for field in ("transfer_date", "reason_codes", "outcome_date", "died_on"):
            if field in fields and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if {"destination_location_id", "destination_name_as_recorded"} & fields:
            _one_destination(self, optional=False)
        check_wfh_pair(self, partial=True)
        return self


class TransferFilters(BaseModel):
    direction: Literal["incoming", "outgoing"] | None = None
    status: Status | None = None
    patient_id: UUID | None = None
    transfer_date_from: date | None = None
    transfer_date_to: date | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.transfer_date_from is not None
            and self.transfer_date_to is not None
            and self.transfer_date_to < self.transfer_date_from
        ):
            raise ValueError("transfer_date_to must not precede transfer_date_from")
        return self


# Responses ------------------------------------------------------------------------------------


class TransferPlace(BaseModel):
    location_id: UUID | None
    name: str
    registered: bool


class TransferChild(BaseModel):
    """What the system holds to recognise the child: name, sex and age, nothing else."""

    first_name: str
    middle_name: str | None
    last_name: str
    sex: ReferenceChoice | None
    date_of_birth: date | None
    age_months_at_otp_admission: int | None


class TransferAnthropometry(BaseModel):
    weight_kg: Decimal | None
    height_length_cm: Decimal | None
    muac_mm: int | None
    wfh_value: Decimal | None
    wfh_reference_standard: WfhStandard | None
    oedema: ReferenceChoice | None


class TransferConditionOnTransfer(TransferAnthropometry):
    appetite_test: ReferenceChoice | None


class TransferMedicine(BaseModel):
    """A routine medicine recorded on the OTP card (2010 p.38: do not repeat it)."""

    medication: ReferenceChoice
    given_on: date
    dosage_as_recorded: str | None


class TransferHint(BaseModel):
    code: str
    message: str


class TransferSlip(BaseModel):
    """The transfer slip: the only patient data a receiving site sees before arrival (P11)."""

    id: UUID
    status: Status
    from_component_code: str
    to_component_code: str
    transfer_date: date
    outcome_date: date | None
    days_since_transfer: int | None
    origin: TransferPlace
    destination: TransferPlace | None
    parent_transfer_id: UUID | None
    child: TransferChild
    otp_registration_number: str | None
    otp_admission_date: date | None
    otp_admission_data: TransferAnthropometry | None
    condition_on_transfer: TransferConditionOnTransfer
    reasons: list[ReferenceChoice]
    other_reason_as_recorded: str | None
    treatment_given_as_recorded: str | None
    comments_as_recorded: str | None
    transport_as_recorded: str | None
    receiving_facility_called: bool | None
    refusal_reason_as_recorded: str | None
    cancellation_reason_as_recorded: str | None
    routine_medicines: list[TransferMedicine]
    hints: list[TransferHint]
    created_at: datetime
    updated_at: datetime


class TransferListItem(BaseModel):
    id: UUID
    status: Status
    from_component_code: str
    to_component_code: str
    transfer_date: date
    outcome_date: date | None
    days_since_transfer: int | None
    origin: TransferPlace
    destination: TransferPlace | None
    child: TransferChild
    otp_registration_number: str | None


class TransferPage(Page[TransferListItem]):
    pass


class TransferReceived(BaseModel):
    """Result of receiving a child by OTP admission."""

    transfer: TransferSlip
    admission: OtpAdmissionDetail
    new_episode_opened: bool
    registration_number_on_slip: str | None
