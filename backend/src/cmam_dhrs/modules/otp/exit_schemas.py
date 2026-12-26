from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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
    episode_closed_by_exit: bool
    recorded_by_user_id: UUID
    hints: list[OtpExitHint]
    created_at: datetime
    updated_at: datetime


class OtpExitDetail(OtpExitView):
    """The exit and its admission; ``admission.episode`` shows whether the Episode is closed."""

    admission: OtpAdmissionDetail


class OtpHistoryExit(BaseModel):
    exit_category: ReferenceChoice
    exit_date: date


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
