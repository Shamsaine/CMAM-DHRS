from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from cmam_dhrs.shared.pagination import Page


class ComponentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name: str
    description: str | None
    is_active: bool
    validation_status: str = (
        "PROVISIONAL — PENDING STAKEHOLDER / CURRENT NATIONAL PROGRAMME VALIDATION"
    )


class LocationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    type: str
    name: str
    code: str | None


class EnrollmentSummary(BaseModel):
    id: UUID
    component_code: str
    component_name: str
    service_location: LocationView
    enrolled_on: date
    ended_on: date | None
    status: Literal["active", "ended"]


class EpisodeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    opened_on: date
    opened_location: LocationView
    closed_on: date | None
    status: Literal["open", "closed"]
    active_enrollment_count: int = 0
    created_at: datetime
    updated_at: datetime


class EpisodeDetail(EpisodeSummary):
    opened_by_user_id: UUID
    closed_by_user_id: UUID | None
    enrollments: list[EnrollmentSummary] = Field(default_factory=list)
    enrollments_has_more: bool = False


class EpisodePage(Page[EpisodeSummary]):
    pass


class EnrollmentPage(Page[EnrollmentSummary]):
    pass


class EpisodeClose(BaseModel):
    """Manual closure of an Episode left open with no active enrollment (Stage 15)."""

    model_config = ConfigDict(extra="forbid")
    closed_on: date
