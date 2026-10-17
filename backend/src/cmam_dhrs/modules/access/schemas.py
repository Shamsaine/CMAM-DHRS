from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from cmam_dhrs.modules.locations.schemas import LocationSummary

CleanName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
RoleCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,99}$")]
ScopeMode = Literal["global", "location"]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoleCreate(StrictInput):
    code: RoleCode
    name: CleanName
    description: str | None = Field(default=None, max_length=1000)
    scope_mode: ScopeMode = "global"


class RolePatch(StrictInput):
    name: CleanName | None = None
    description: str | None = Field(default=None, max_length=1000)
    scope_mode: ScopeMode | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def nonnullable_fields(self):
        for key in self.model_fields_set - {"description"}:
            if getattr(self, key) is None:
                raise ValueError("Field cannot be null")
        return self


class PermissionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    name: str
    description: str | None
    is_system: bool


class RoleView(PermissionView):
    scope_mode: ScopeMode
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RoleDetail(RoleView):
    permission_codes: list[str]


class PermissionReplacement(StrictInput):
    permission_codes: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        max_length=100
    )


class AssignmentCreate(StrictInput):
    user_id: UUID
    role_code: RoleCode


class ReasonInput(StrictInput):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AssignmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_account_id: UUID
    role_id: UUID
    assigned_at: datetime
    assigned_by_user_id: UUID | None
    revoked_at: datetime | None
    revoked_by_user_id: UUID | None
    revocation_reason: str | None


class EffectiveRole(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name: str


class LocationAssignmentCreate(AssignmentCreate):
    location_id: UUID


class LocationAssignmentView(AssignmentView):
    location_id: UUID


class LocationScope(BaseModel):
    assignment_id: UUID
    location: LocationSummary
    role: EffectiveRole
    permissions: list[str]


class AccessView(BaseModel):
    user_id: UUID
    global_roles: list[EffectiveRole]
    permissions: list[str]

    location_scopes: list[LocationScope] = Field(default_factory=list)
