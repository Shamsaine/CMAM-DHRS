from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from cmam_dhrs.modules.access.schemas import StrictInput
from cmam_dhrs.modules.auth.models import AccountStatus
from cmam_dhrs.modules.auth.schemas import normalize_email

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
JobTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class StaffFields(StrictInput):
    first_name: Name
    middle_name: Name | None = None
    last_name: Name
    phone_number: Phone | None = None
    staff_identifier: Name | None = None
    job_title: JobTitle | None = None

    @field_validator("*", mode="before")
    @classmethod
    def printable(cls, value):
        if isinstance(value, str) and not value.isprintable():
            raise ValueError("Use printable characters")
        return value


class StaffCreate(StaffFields):
    email: str = Field(max_length=320)

    @field_validator("email")
    @classmethod
    def normalized(cls, value: str) -> str:
        return normalize_email(value)


class StaffPatch(StaffFields):
    first_name: Name | None = None
    last_name: Name | None = None

    @model_validator(mode="after")
    def required_names(self):
        for key in {"first_name", "last_name"} & self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError("Name cannot be null")
        return self


class StaffView(StaffFields):
    id: UUID
    user_account_id: UUID
    email: str
    account_status: AccountStatus
    activated_at: datetime | None
    created_at: datetime
    updated_at: datetime
