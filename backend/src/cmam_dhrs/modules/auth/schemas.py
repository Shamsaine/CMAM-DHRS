from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


def normalize_email(value: str) -> str:
    if not isinstance(value, str) or len(value) > 320:
        raise ValueError("Invalid email address")
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Invalid email address") from None


PasswordInput = Annotated[SecretStr, Field(min_length=1, max_length=128)]


class LoginInput(BaseModel):
    email: str = Field(max_length=320)
    password: PasswordInput

    @field_validator("email")
    @classmethod
    def normalized_email(cls, value: str) -> str:
        return normalize_email(value)


class ChangePasswordInput(BaseModel):
    current_password: PasswordInput
    new_password: PasswordInput


class ActivationInput(BaseModel):
    token: SecretStr = Field(min_length=1, max_length=128)
    password: PasswordInput


class AccountView(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)
    id: UUID
    email: str
    status: Literal["pending_activation", "active", "disabled"]
    activated_at: datetime | None
    last_login_at: datetime | None


class TokenResponse(BaseModel):
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AccountView
