from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.otp.schemas import OtpAdmissionDetail, ReferenceChoice, _text
from cmam_dhrs.shared.pagination import Page

ExitCategoryCode = _text(100)
RecordedText = _text(500)
NonNegativeInt = Annotated[int, Field(ge=0, strict=True)]


class StrictExitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(
            (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127 for char in value
        ):
            raise ValueError("Control characters are not supported")
        return value


class OtpExitFields(StrictExitInput):
    final_visit_id: UUID | None = None
    discharge_rutf_sachets: NonNegativeInt | None = None
    referred_to_sfp: bool | None = None
    cause_of_death_as_recorded: RecordedText | None = None
    default_reason_as_recorded: RecordedText | None = None
    # Stage 17 (P23): defaulter only; the date on which the child was known to be alive.
    defaulter_confirmed_on: date | None = None


class OtpExitCreate(OtpExitFields):
    exit_category_code: ExitCategoryCode
    exit_date: date


class OtpExitCorrection(OtpExitFields):
    expected_updated_at: datetime
    exit_category_code: ExitCategoryCode | None = None
    exit_date: date | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one exit field must be corrected")
        for field in ("exit_category_code", "exit_date"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class OtpExitHint(BaseModel):
    """A consistency hint shown to staff; it never blocks or changes the exit."""

    code: str
    message: str


class OtpExitFollowUpReportView(BaseModel):
    """A death report on a defaulter exit (P24); a withdrawn report stays readable."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    learned_on: date
    died_on: date | None
    cause_of_death_as_recorded: str | None
    otp_home_visit_id: UUID | None
    withdrawn_on: date | None
    withdrawal_reason_as_recorded: str | None
    recorded_by_user_id: UUID
    withdrawn_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class OtpExitView(BaseModel):
    id: UUID
    otp_admission_id: UUID
    exit_category: ReferenceChoice
    exit_date: date
    final_visit_id: UUID | None
    discharge_rutf_sachets: int | None
    referred_to_sfp: bool | None
    cause_of_death_as_recorded: str | None
    default_reason_as_recorded: str | None
    defaulter_confirmed_on: date | None
    # "confirmed" or "unconfirmed" for a defaulter exit (2016 7.1, p.80); null otherwise.
    defaulter_confirmation: Literal["confirmed", "unconfirmed"] | None
    # The active death report (later news, 2016 p.80 "change of category"), or null.
    death_report: OtpExitFollowUpReportView | None
    episode_closed_by_exit: bool
    recorded_by_user_id: UUID
    hints: list[OtpExitHint]
    created_at: datetime
    updated_at: datetime


class OtpExitDetail(OtpExitView):
    """The exit and its admission; ``admission.episode`` shows whether the Episode is closed."""

    withdrawn_death_reports: list[OtpExitFollowUpReportView]
    admission: OtpAdmissionDetail


class OtpHistoryExit(BaseModel):
    exit_category: ReferenceChoice
    exit_date: date
    defaulter_confirmation: Literal["confirmed", "unconfirmed"] | None
    death_reported: bool


class OtpHistoryEpisode(BaseModel):
    id: UUID
    status: Literal["open", "closed"]
    closed_on: date | None


class OtpHistoryTransfer(BaseModel):
    """A transfer in or out of the admission (Stage 16): date, movement and status, as facts."""

    transfer_id: UUID
    transfer_date: date
    status: str
    from_component_code: str
    to_component_code: str


class OtpAdmissionHistoryItem(BaseModel):
    """One OTP admission of the Patient. Facts only; nothing is compared with a rule value."""

    otp_admission_id: UUID
    admission_date: date
    form_version: str
    service_location_id: UUID
    entry_category: ReferenceChoice | None
    entry_subtype: ReferenceChoice | None
    previous_otp_admission_id: UUID | None
    episode: OtpHistoryEpisode
    enrollment_status: Literal["active", "ended"]
    exit_visible: bool
    exit: OtpHistoryExit | None
    days_since_previous_exit: int | None
    # Stage 16: shown only where the caller holds transfers.read at the admission's site.
    transfers_visible: bool
    transfer_in: OtpHistoryTransfer | None
    transfers_out: list[OtpHistoryTransfer]


class OtpAdmissionHistoryPage(Page[OtpAdmissionHistoryItem]):
    patient_id: UUID


def _aware(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("expected_updated_at must include a timezone")
    return value


class OtpDeathReportCreate(StrictExitInput):
    """An unconfirmed defaulter later found to have died (P24). The exit does not change."""

    learned_on: date
    died_on: date | None = None
    cause_of_death_as_recorded: RecordedText | None = None
    otp_home_visit_id: UUID | None = None


class OtpDeathReportCorrection(StrictExitInput):
    expected_updated_at: datetime
    learned_on: date | None = None
    died_on: date | None = None
    cause_of_death_as_recorded: RecordedText | None = None
    otp_home_visit_id: UUID | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        return _aware(value)

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one death report field must be corrected")
        if "learned_on" in self.model_fields_set and self.learned_on is None:
            raise ValueError("learned_on cannot be null")
        return self


class OtpDeathReportWithdrawal(StrictExitInput):
    expected_updated_at: datetime
    withdrawn_on: date
    withdrawal_reason_as_recorded: RecordedText

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        return _aware(value)


class OtpDefaulterFilters(BaseModel):
    service_location_id: UUID | None = None
    exit_date_from: date | None = None
    exit_date_to: date | None = None
    confirmation: Literal["confirmed", "unconfirmed"] | None = None
    death_reported: bool | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.exit_date_from is not None
            and self.exit_date_to is not None
            and self.exit_date_to < self.exit_date_from
        ):
            raise ValueError("exit_date_to must not precede exit_date_from")
        return self


class OtpListChild(BaseModel):
    first_name: str
    middle_name: str | None
    last_name: str
    sex: ReferenceChoice | None


class OtpHomeVisitBrief(BaseModel):
    id: UUID
    status: Literal["requested", "completed", "cancelled"]
    requested_on: date
    visited_on: date | None


class OtpDefaulterItem(BaseModel):
    """One defaulter exit; facts only. Nothing is compared with the 2-month window."""

    otp_exit_record_id: UUID
    otp_admission_id: UUID
    patient_id: UUID
    child: OtpListChild
    otp_registration_number: str | None
    service_location: LocationView
    exit_date: date
    days_since_exit: int
    default_reason_as_recorded: str | None
    defaulter_confirmation: Literal["confirmed", "unconfirmed"]
    death_reported: bool
    # Only where the caller holds otp.home_visits.read at the site.
    home_visits_visible: bool
    latest_home_visit: OtpHomeVisitBrief | None
    # A later admission linked through previous_otp_admission_id, only when readable.
    returned_admission_id: UUID | None


class OtpDefaulterPage(Page[OtpDefaulterItem]):
    pass
