from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]{0,99}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Description = Annotated[str, Field(max_length=1000)]
Order = Annotated[int, Field(ge=0, le=2147483647)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetCreate(StrictInput):
    code: Code
    name: Name
    description: Description | None = None


class SetPatch(StrictInput):
    name: Name | None = None
    description: Description | None = None

    @model_validator(mode="after")
    def nonnull_name(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Name cannot be null")
        return self


class ValueCreate(StrictInput):
    code: Code
    label: Name
    description: Description | None = None
    sort_order: Order = 0
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be on or after valid_from")
        return self


class ValuePatch(StrictInput):
    label: Name | None = None
    description: Description | None = None
    sort_order: Order | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def nonnull_fields(self):
        for key in self.model_fields_set & {"label", "sort_order"}:
            if getattr(self, key) is None:
                raise ValueError("Field cannot be null")
        return self


class SetView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    name: str
    description: str | None
    is_system: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ValueView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    reference_set_id: UUID
    code: str
    label: str
    description: str | None
    sort_order: int
    is_active: bool
    valid_from: date | None
    valid_to: date | None
    created_at: datetime
    updated_at: datetime
