from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas.auth_schema import LoginRequest, TokenPayload, TokenResponse
from app.schemas.user_schema import UserCreate, UserInDB, UserPublic


def test_user_create_normalizes_email() -> None:
    payload = UserCreate(email="  User@Example.COM  ", password="StrongPassword1!")

    assert payload.email == "user@example.com"


def test_user_create_rejects_short_passwords() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password="short123")


def test_user_create_rejects_passwords_with_edge_whitespace() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password=" StrongPassword1!")


def test_user_create_requires_uppercase_letter() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password="strongpassword1!")


def test_user_create_requires_lowercase_letter() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password="STRONGPASSWORD1!")


def test_user_create_requires_number() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password="StrongPassword!")


def test_user_create_requires_special_character() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="user@example.com", password="StrongPassword1")


def test_user_create_accepts_valid_password() -> None:
    payload = UserCreate(email="user@example.com", password="StrongPassword1!")

    assert payload.password == "StrongPassword1!"


def test_login_request_allows_short_passwords_but_normalizes_email() -> None:
    payload = LoginRequest(email=" User@Example.COM ", password="a")

    assert payload.email == "user@example.com"
    assert payload.password == "a"


def test_user_create_allows_passwords_up_to_256_characters() -> None:
    payload = UserCreate(email="user@example.com", password="Aa1!" + ("a" * 252))

    assert payload.password == "Aa1!" + ("a" * 252)


def test_user_public_rejects_unexpected_fields_from_dict() -> None:
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        UserPublic.model_validate(
            {
                "id": 1,
                "email": "user@example.com",
                "is_active": True,
                "is_superuser": False,
                "last_login_at": None,
                "created_at": now,
                "updated_at": now,
                "unexpected": "value",
            }
        )


def test_user_public_accepts_user_in_db_instance() -> None:
    now = datetime.now(timezone.utc)
    db_user = UserInDB(
        id=1,
        email="user@example.com",
        hashed_password="hashed-password",
        is_active=True,
        is_superuser=False,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )

    public_user = UserPublic.model_validate(db_user)

    assert public_user.id == db_user.id
    assert public_user.email == db_user.email


def test_token_response_rejects_unexpected_fields() -> None:
    with pytest.raises(ValidationError):
        TokenResponse(
            access_token="token",
            expires_in=3600,
            unexpected="value",
        )


def test_token_response_valid() -> None:
    token = TokenResponse(access_token="abc", expires_in=3600)

    assert token.token_type == "bearer"


def test_token_payload_parsing() -> None:
    now = datetime.now(timezone.utc)

    parsed = TokenPayload.model_validate(
        {
            "sub": "1",
            "token_type": "access",
            "iat": now,
            "exp": now,
        }
    )

    assert parsed.user_id == 1
