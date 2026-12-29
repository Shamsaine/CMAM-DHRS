"""Schemas for the follow-up list and OTP home visits (Stage 17)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cmam_dhrs.modules.cmam.schemas import LocationView
from cmam_dhrs.modules.otp.exit_schemas import OtpListChild
from cmam_dhrs.modules.otp.schemas import ReferenceChoice, ReferenceCode, _text
from cmam_dhrs.shared.pagination import Page

ChildStatus = Literal["alive", "died", "not_known"]
HomeVisitStatus = Literal["requested", "completed", "cancelled"]
Note = _text(1000)
Name = _text(200)
Reason = _text(500)
ReasonCodes = Annotated[list[ReferenceCode], Field(min_length=1, max_length=20)]
AbsenceReasonCodes = Annotated[list[ReferenceCode], Field(max_length=20)]
NonNegativeInt = Annotated[int, Field(ge=0)]
RESULT_FIELDS = (
    "visited_on",
    "visited_by_name_as_recorded",
    "child_status",
    "findings_as_recorded",
    "agreed_plan_as_recorded",
    "absence_reason_codes",
)
REQUIRED_RESULT_FIELDS = ("visited_on", "visited_by_name_as_recorded", "child_status")


class StrictHomeVisitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(
            (ord(char) < 32 and char not in "\n\r\t") or ord(char) == 127 for char in value
        ):
            raise ValueError("Control characters are not supported")
        return value


class OtpHomeVisitResult(StrictHomeVisitInput):
    """What the volunteer or worker reported (2010 p.29); a user records it (P26)."""

    visited_on: date
    visited_by_name_as_recorded: Name
    # "not_known" when nobody was found at home.
    child_status: ChildStatus
    findings_as_recorded: Note | None = None
    agreed_plan_as_recorded: Note | None = None
    absence_reason_codes: AbsenceReasonCodes = []


class OtpHomeVisitCreate(StrictHomeVisitInput):
    """A request, or a visit already made recorded in one step (with the result fields)."""

    requested_on: date
    reason_codes: ReasonCodes
    request_note_as_recorded: Note | None = None
    assigned_to_name_as_recorded: Name | None = None
    component_transfer_id: UUID | None = None
    otp_follow_up_visit_id: UUID | None = None
    visited_on: date | None = None
    visited_by_name_as_recorded: Name | None = None
    child_status: ChildStatus | None = None
    findings_as_recorded: Note | None = None
    agreed_plan_as_recorded: Note | None = None
    absence_reason_codes: AbsenceReasonCodes | None = None

    @property
    def completed(self):
        return bool(set(RESULT_FIELDS) & self.model_fields_set)

    @model_validator(mode="after")
    def result_is_complete(self):
        if self.completed and any(getattr(self, f) is None for f in REQUIRED_RESULT_FIELDS):
            raise ValueError(
                "A visit recorded in one step needs visited_on, visited_by_name_as_recorded "
                "and child_status"
            )
        return self


class OtpHomeVisitCancel(StrictHomeVisitInput):
    cancelled_on: date
    cancellation_reason_as_recorded: Reason


class OtpHomeVisitCorrection(StrictHomeVisitInput):
    """Dates, reasons, names, texts, child_status and links; never the status or admission."""

    expected_updated_at: datetime
    requested_on: date | None = None
    reason_codes: ReasonCodes | None = None
    request_note_as_recorded: Note | None = None
    assigned_to_name_as_recorded: Name | None = None
    component_transfer_id: UUID | None = None
    otp_follow_up_visit_id: UUID | None = None
    visited_on: date | None = None
    visited_by_name_as_recorded: Name | None = None
    child_status: ChildStatus | None = None
    findings_as_recorded: Note | None = None
    agreed_plan_as_recorded: Note | None = None
    absence_reason_codes: AbsenceReasonCodes | None = None
    cancelled_on: date | None = None
    cancellation_reason_as_recorded: Reason | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def expected_version_is_timezone_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expected_updated_at must include a timezone")
        return value

    @model_validator(mode="after")
    def correction_is_bounded(self):
        if not self.model_fields_set - {"expected_updated_at"}:
            raise ValueError("At least one home visit field must be corrected")
        for field in ("requested_on", "reason_codes"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class OtpHomeVisitFilters(BaseModel):
    status: HomeVisitStatus | None = None
    service_location_id: UUID | None = None
    requested_from: date | None = None
    requested_to: date | None = None
    reason_code: ReferenceCode | None = None

    @model_validator(mode="after")
    def date_range_ordered(self):
        if (
            self.requested_from is not None
            and self.requested_to is not None
            and self.requested_to < self.requested_from
        ):
            raise ValueError("requested_to must not precede requested_from")
        return self


class OtpHomeVisitHint(BaseModel):
    """Which record staff may need to make next. Computed on read; performs nothing."""

    code: Literal["RECORD_OTP_EXIT_DIED", "RECORD_DEATH_IN_TRANSIT", "RECORD_DEATH_REPORT"]
    message: str


class OtpHomeVisitView(BaseModel):
    id: UUID
    otp_admission_id: UUID
    status: HomeVisitStatus
    requested_on: date
    reasons: list[ReferenceChoice]
    request_note_as_recorded: str | None
    assigned_to_name_as_recorded: str | None
    component_transfer_id: UUID | None
    otp_follow_up_visit_id: UUID | None
    visited_on: date | None
    visited_by_name_as_recorded: str | None
    child_status: ChildStatus | None
    findings_as_recorded: str | None
    agreed_plan_as_recorded: str | None
    absence_reasons: list[ReferenceChoice]
    cancelled_on: date | None
    cancellation_reason_as_recorded: str | None
    requested_by_user_id: UUID
    closed_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class OtpHomeVisitListItem(OtpHomeVisitView):
    """List entry: the child's name and the site, never a phone number or caregiver."""

    patient_id: UUID
    child: OtpListChild
    otp_registration_number: str | None
    service_location: LocationView


class OtpCaregiverContact(BaseModel):
    """The current primary caregiver, read live; shown only on the detail (no address, O20)."""

    first_name: str
    middle_name: str | None
    last_name: str
    phone_number: str | None


class OtpHomeVisitDetail(OtpHomeVisitListItem):
    enrollment_status: Literal["active", "ended"]
    primary_caregiver: OtpCaregiverContact | None
    hints: list[OtpHomeVisitHint]


class OtpHomeVisitPage(Page[OtpHomeVisitListItem]):
    pass


class OtpFollowUpFilters(BaseModel):
    """Every threshold is chosen by the caller; the server has none (P21)."""

    service_location_id: UUID | None = None
    min_recorded_consecutive_absences: NonNegativeInt | None = None
    last_attended_before: date | None = None
    has_open_home_visit: bool | None = None


class OtpFollowUpItem(BaseModel):
    """A child in OTP care (active enrollment, open Episode) with plain attendance facts."""

    otp_admission_id: UUID
    patient_id: UUID
    child: OtpListChild
    otp_registration_number: str | None
    service_location: LocationView
    admission_date: date
    last_attended_on: date
    days_since_last_attended: int
    recorded_consecutive_absences: int
    last_recorded_absence_on: date | None
    community_health_worker_name: str | None
    # Only where the caller holds otp.home_visits.read at the site.
    home_visits_visible: bool
    open_home_visit_id: UUID | None


class OtpFollowUpPage(Page[OtpFollowUpItem]):
    pass
