from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

    model_config = ConfigDict(extra="forbid")

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return str(value).strip().lower()


class TokenPayload(BaseModel):
    sub: str
    token_type: Literal["access"]
    email: EmailStr | None = None
    is_superuser: bool = False
    iat: datetime
    exp: datetime

    model_config = ConfigDict(extra="ignore")

    @property
    def user_id(self) -> int:
        return int(self.sub)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int

    model_config = ConfigDict(extra="forbid")
