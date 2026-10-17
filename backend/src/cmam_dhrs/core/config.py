from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = Field(default="cmam-dhrs-api", min_length=1)
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_version: str = Field(default="0.1.0", min_length=1)
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    database_url: SecretStr
    redis_url: SecretStr
    secret_key: SecretStr
    redis_required: bool = True
    cors_origins: list[str] = Field(default_factory=list)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    infrastructure_timeout_seconds: float = Field(default=5, gt=0, le=30)

    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    jwt_issuer: str = Field(default="cmam-dhrs", min_length=1, max_length=200)
    jwt_audience: str = Field(default="cmam-dhrs-apps", min_length=1, max_length=200)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=90)
    activation_token_ttl_hours: int = Field(default=24, ge=1, le=72)
    auth_cookie_name: str = Field(default="cmam_refresh", pattern=r"^[a-zA-Z0-9_]{1,64}$")
    auth_cookie_secure: bool = True
    auth_cookie_samesite: Literal["strict", "lax"] = "strict"
    auth_login_account_limit: int = Field(default=5, ge=1, le=1000)
    auth_login_ip_limit: int = Field(default=30, ge=1, le=5000)
    auth_login_window_seconds: int = Field(default=300, ge=1, le=3600)
    auth_rate_limit_prefix: str = Field(
        default="cmam:auth:login", pattern=r"^[a-zA-Z0-9:_-]{1,80}$"
    )

    @property
    def auth_cookie_path(self) -> str:
        return f"{self.api_v1_prefix}/auth"

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if (
            not value.startswith("/")
            or value.endswith("/")
            or any(part in value for part in ("?", "#", "{", "}", " ", "//"))
        ):
            raise ValueError("API prefix must be an absolute path without a trailing slash")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            valid = url.drivername == "postgresql+asyncpg" and url.host and url.database
        except Exception:
            valid = False
        if not valid:
            raise ValueError("DATABASE_URL must be a PostgreSQL asyncpg URL with host and database")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis(cls, value: SecretStr) -> SecretStr:
        try:
            url = urlsplit(value.get_secret_value())
            valid = url.scheme in {"redis", "rediss"} and url.hostname and url.port != 0
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("REDIS_URL must be a redis:// or rediss:// URL with a host")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            url = urlsplit(origin)
            if (
                url.scheme not in {"http", "https"}
                or not url.hostname
                or url.username
                or url.password
                or url.path
                or url.query
                or url.fragment
                or "*" in origin
            ):
                raise ValueError("CORS origins must be explicit HTTP(S) origins without paths")
        return origins

    @model_validator(mode="after")
    def production_policy(self) -> "Settings":
        if not self.secret_key.get_secret_value().strip():
            raise ValueError("SECRET_KEY must not be empty")
        if self.app_env in {"staging", "production"}:
            secret = self.secret_key.get_secret_value()
            if (
                len(secret) < 32
                or len(set(secret)) < 12
                or any(
                    word in secret.lower()
                    for word in ("development", "change", "example", "secret")
                )
            ):
                raise ValueError(
                    "Set a strong, randomly generated SECRET_KEY for staging/production"
                )
            if not self.auth_cookie_secure:
                raise ValueError("AUTH_COOKIE_SECURE must be true in staging/production")
            if self.debug:
                raise ValueError("DEBUG must be false in staging/production")
            if not self.redis_required:
                raise ValueError("Redis is required in staging/production")
            url = make_url(self.database_url.get_secret_value())
            if not url.password or url.password.lower() in {
                "cmam_dev_password",
                "password",
                "postgres",
                "cmam",
                "changeme",
            }:
                raise ValueError("Set a non-default database password for staging/production")
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("Staging/production CORS origins must use HTTPS")
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.app_env in {"development", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
