from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

LocationType = Literal["state", "lga", "ward", "community", "facility"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Code = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=100)
]


class LocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: LocationType
    name: Name
    code: Code | None = None
    parent_id: UUID | None = None


class LocationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    code: Code | None = None

    @model_validator(mode="after")
    def name_not_null(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Name cannot be null")
        return self


class LocationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    type: LocationType
    name: str
    code: str | None
    parent_id: UUID | None
    is_active: bool


class LocationView(LocationSummary):
    created_at: datetime
    updated_at: datetime
