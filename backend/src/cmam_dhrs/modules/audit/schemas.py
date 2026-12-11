from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from cmam_dhrs.modules.audit.events import Category, Outcome, Source


class AuditView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    event_code: str
    category: Category
    outcome: Outcome
    actor_user_id: UUID | None
    resource_type: str | None
    resource_id: UUID | None
    location_id: UUID | None
    request_id: UUID | None
    source: Source
    details: dict[str, Any]
    occurred_at: datetime


class AuditFilters(BaseModel):
    event_code: str | None = Field(None, min_length=1, max_length=100)
    category: Category | None = None
    actor_user_id: UUID | None = None
    resource_type: str | None = Field(None, min_length=1, max_length=100)
    resource_id: UUID | None = None
    location_id: UUID | None = None
    request_id: UUID | None = None
    source: Source | None = None
    outcome: Outcome | None = None
    occurred_from: AwareDatetime | None = None
    occurred_to: AwareDatetime | None = None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.occurred_from and self.occurred_to and self.occurred_to < self.occurred_from:
            raise ValueError("occurred_to must be on or after occurred_from")
        return self
