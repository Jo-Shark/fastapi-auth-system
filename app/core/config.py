from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parents[1]
LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(APP_DIR / "database.env", APP_DIR / "jwt_sec.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    secret_key: SecretStr = Field(validation_alias="SECRET_KEY")
    algorithm: Literal["HS256", "HS384", "HS512"] = Field(
        default="HS256",
        validation_alias="ALGORITHM",
    )
    access_token_expire_minutes: int = Field(
        default=30,
        ge=1,
        le=60 * 24,
        validation_alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    verify_db_on_startup: bool = Field(
        default=True,
        validation_alias="VERIFY_DB_ON_STARTUP",
    )

    db_name: str = Field(validation_alias="DB_NAME")
    db_user: str = Field(validation_alias="DB_USER")
    db_password: SecretStr = Field(
        validation_alias=AliasChoices("DB_PASSWORD", "PASSWORD")
    )
    db_host: str = Field(validation_alias=AliasChoices("DB_HOST", "HOST"))
    db_port: int = Field(
        validation_alias=AliasChoices("DB_PORT", "PORT"),
        ge=1,
        le=65535,
    )
    db_connect_timeout_seconds: int = Field(
        default=5,
        ge=1,
        le=30,
        validation_alias="DB_CONNECT_TIMEOUT_SECONDS",
    )
    db_pool_min_size: int = Field(
        default=1,
        ge=1,
        le=20,
        validation_alias="DB_POOL_MIN_SIZE",
    )
    db_pool_max_size: int = Field(
        default=10,
        ge=1,
        le=100,
        validation_alias="DB_POOL_MAX_SIZE",
    )
    db_pool_timeout_seconds: int = Field(
        default=10,
        ge=1,
        le=60,
        validation_alias="DB_POOL_TIMEOUT_SECONDS",
    )
    db_application_name: str = Field(
        default="backend_fastapi",
        validation_alias="DB_APPLICATION_NAME",
    )
    db_sslmode: Literal[
        "disable",
        "allow",
        "prefer",
        "require",
        "verify-ca",
        "verify-full",
    ] | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_SSLMODE", "PGSSLMODE"),
    )
    db_sslrootcert: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_SSLROOTCERT", "PGSSLROOTCERT"),
    )
    db_sslcert: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_SSLCERT", "PGSSLCERT"),
    )
    db_sslkey: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_SSLKEY", "PGSSLKEY"),
    )
    max_failed_login_attempts: int = Field(
        default=5,
        ge=1,
        le=20,
        validation_alias="MAX_FAILED_LOGIN_ATTEMPTS",
    )
    failed_login_window_seconds: int = Field(
        default=300,
        ge=1,
        le=3600,
        validation_alias="FAILED_LOGIN_WINDOW_SECONDS",
    )
    login_lockout_seconds: int = Field(
        default=900,
        ge=1,
        le=24 * 60 * 60,
        validation_alias="LOGIN_LOCKOUT_SECONDS",
    )
    login_throttle_backend: Literal["database", "memory"] = Field(
        default="database",
        validation_alias="LOGIN_THROTTLE_BACKEND",
    )
    trust_proxy_headers_for_login: bool = Field(
        default=False,
        validation_alias="TRUST_PROXY_HEADERS_FOR_LOGIN",
    )

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long.")
        return value

    @field_validator("db_name", "db_user", "db_host", "db_application_name")
    @classmethod
    def validate_non_empty_strings(cls, value: str) -> str:
        cleaned_value = value.strip()
        if not cleaned_value:
            raise ValueError("Environment value cannot be empty.")
        return cleaned_value

    @field_validator(
        "db_sslmode",
        "db_sslrootcert",
        "db_sslcert",
        "db_sslkey",
        mode="before",
    )
    @classmethod
    def normalize_optional_string(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned_value = str(value).strip()
        return cleaned_value or None

    @field_validator("db_password")
    @classmethod
    def validate_db_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value():
            raise ValueError("Database password cannot be empty.")
        return value

    @model_validator(mode="after")
    def validate_pool_settings(self) -> "Settings":
        if self.db_pool_min_size > self.db_pool_max_size:
            raise ValueError("DB_POOL_MIN_SIZE cannot be greater than DB_POOL_MAX_SIZE.")
        if (self.db_sslcert is None) != (self.db_sslkey is None):
            raise ValueError("DB_SSLCERT and DB_SSLKEY must be provided together.")
        if (
            self.db_sslmode in {"verify-ca", "verify-full"}
            and self.db_sslrootcert is None
        ):
            raise ValueError(
                "DB_SSLROOTCERT is required when DB_SSLMODE verifies the server certificate."
            )
        return self

    @property
    def secret_key_value(self) -> str:
        return self.secret_key.get_secret_value()

    @property
    def db_password_value(self) -> str:
        return self.db_password.get_secret_value()

    @property
    def db_sslmode_value(self) -> str:
        if self.db_sslmode is not None:
            return self.db_sslmode

        if self.db_host in LOCAL_DB_HOSTS:
            return "disable"

        return "require"

    @property
    def access_token_expire_seconds(self) -> int:
        return self.access_token_expire_minutes * 60


settings = Settings()
