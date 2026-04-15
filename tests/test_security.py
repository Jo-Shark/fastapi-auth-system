from datetime import timedelta
import warnings

import pytest
from jose import JWTError, jwt

from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    get_access_token_expires_in,
    hash_password,
    verify_password,
)


def test_hash_password_suppresses_argon2_version_deprecation_warning() -> None:
    with warnings.catch_warnings(record=True) as captured_warnings:
        warnings.simplefilter("always")
        hashed_password = hash_password("StrongPassword123!")

    assert hashed_password
    assert not any(
        "argon2.__version__" in str(warning.message)
        for warning in captured_warnings
    )


def test_hash_password_round_trip() -> None:
    password = "StrongPassword123!"
    hashed_password = hash_password(password)

    assert hashed_password != password
    assert verify_password(password, hashed_password)
    assert not verify_password("wrong-password", hashed_password)
    assert not verify_password(password, None)


def test_create_access_token_uses_default_expiration_minutes() -> None:
    token = create_access_token(subject="alice@example.com")
    claims = jwt.get_unverified_claims(token)

    lifetime_seconds = claims["exp"] - claims["iat"]

    assert claims["sub"] == "alice@example.com"
    assert lifetime_seconds == get_access_token_expires_in()


def test_create_access_token_requires_keyword_subject() -> None:
    with pytest.raises(TypeError):
        create_access_token("alice@example.com")


def test_create_access_token_respects_custom_expiration() -> None:
    token = create_access_token(
        subject="alice@example.com",
        expire_delta=timedelta(minutes=5),
    )
    claims = jwt.decode(
        token,
        settings.secret_key_value,
        algorithms=[settings.algorithm],
    )

    lifetime_seconds = claims["exp"] - claims["iat"]

    assert claims["sub"] == "alice@example.com"
    assert lifetime_seconds == 5 * 60


def test_get_access_token_expires_in_respects_custom_expiration() -> None:
    assert get_access_token_expires_in(timedelta(minutes=5)) == 5 * 60


def test_decode_access_token_round_trip() -> None:
    token = create_access_token(subject="123")

    claims = decode_access_token(token)

    assert claims.sub == "123"
    assert claims.user_id == 123


def test_access_token_contains_access_token_type() -> None:
    token = create_access_token(subject="123")

    claims = decode_access_token(token)

    assert claims.token_type == "access"


def test_decode_access_token_rejects_non_access_token_type() -> None:
    token = jwt.encode(
        {
            "sub": "123",
            "token_type": "refresh",
            "iat": 1,
            "exp": 9999999999,
        },
        settings.secret_key_value,
        algorithm=settings.algorithm,
    )

    with pytest.raises(JWTError):
        decode_access_token(token)
