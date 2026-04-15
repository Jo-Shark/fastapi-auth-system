from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jose import JWTError
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from app.core import dependencies
from app.schemas.user_schema import CurrentUser, UserInDB


def build_user(*, user_id: int = 1, is_active: bool = True) -> UserInDB:
    now = datetime.now(timezone.utc)
    return UserInDB(
        id=user_id,
        email="user@example.com",
        hashed_password="hashed-password",
        is_active=is_active,
        is_superuser=False,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )


def test_get_current_user_returns_current_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_user = build_user(user_id=7)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: SimpleNamespace(user_id=7),
    )

    current_user = dependencies.get_current_user(
        credentials,
        lambda user_id: db_user if user_id == 7 else None,
    )

    assert isinstance(current_user, CurrentUser)
    assert current_user.id == 7
    assert current_user.email == db_user.email
    assert current_user.is_active == db_user.is_active


def test_get_current_user_rejects_non_access_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: (_ for _ in ()).throw(JWTError("Invalid access token.")),
    )

    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(credentials, lambda _: build_user(user_id=7))

    assert exc_info.value.status_code == 401
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


def test_get_current_user_rejects_missing_credentials() -> None:
    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(None)

    assert exc_info.value.status_code == 401
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


def test_get_current_user_rejects_missing_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: SimpleNamespace(user_id=7),
    )
    monkeypatch.setattr(dependencies, "get_user_by_id", lambda _: None)

    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(credentials)

    assert exc_info.value.status_code == 401
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


def test_get_current_user_rejects_inactive_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: SimpleNamespace(user_id=7),
    )
    monkeypatch.setattr(
        dependencies,
        "get_user_by_id",
        lambda _: build_user(user_id=7, is_active=False),
    )

    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(credentials)

    assert exc_info.value.status_code == 403


def test_get_current_user_returns_503_when_user_lookup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: SimpleNamespace(user_id=7),
    )

    def failing_loader(_: int) -> UserInDB | None:
        raise OperationalError("DB down")

    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(credentials, failing_loader)

    assert exc_info.value.status_code == 503


def test_get_current_user_returns_503_when_user_lookup_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")

    monkeypatch.setattr(
        dependencies,
        "decode_access_token",
        lambda _: SimpleNamespace(user_id=7),
    )

    def timing_out_loader(_: int) -> UserInDB | None:
        raise PoolTimeout("Pool exhausted")

    with pytest.raises(HTTPException) as exc_info:
        dependencies.get_current_user(credentials, timing_out_loader)

    assert exc_info.value.status_code == 503
