from datetime import datetime, timezone

import pytest
from psycopg.errors import UniqueViolation

from app.crud import user as user_crud
from app.schemas.user_schema import UserCreate, UserInDB


class FakeCursor:
    def __init__(
        self,
        *,
        row: dict[str, object] | None = None,
        rowcount: int = 1,
        execute_error: Exception | None = None,
    ) -> None:
        self.row = row
        self.rowcount = rowcount
        self.execute_error = execute_error
        self.query: str | None = None
        self.params: tuple[str | int, ...] | None = None

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute(self, query: str, params: tuple[str | int, ...]) -> None:
        self.query = query
        self.params = params
        if self.execute_error is not None:
            raise self.execute_error

    def fetchone(self) -> dict[str, object] | None:
        return self.row


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor

    def __enter__(self) -> "FakeConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> FakeCursor:
        return self._cursor


def build_user_row() -> dict[str, object]:
    now = datetime.now(timezone.utc)
    return {
        "id": 1,
        "email": "user@example.com",
        "hashed_password": "hashed-password",
        "is_active": True,
        "is_superuser": False,
        "last_login_at": None,
        "created_at": now,
        "updated_at": now,
    }


def test_create_user_returns_typed_user(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = UserCreate(email="user@example.com", password="StrongPassword123!")
    cursor = FakeCursor(row=build_user_row())

    monkeypatch.setattr(user_crud, "hash_password", lambda _: "hashed-password")
    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user = user_crud.create_user(payload)

    assert isinstance(user, UserInDB)
    assert user.email == "user@example.com"
    assert cursor.query is not None
    assert "INSERT INTO users" in cursor.query
    assert "ON CONFLICT DO NOTHING" not in cursor.query


def test_get_user_by_email_normalizes_email(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor = FakeCursor(row=build_user_row())

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user = user_crud.get_user_by_email("  USER@Example.COM  ")

    assert isinstance(user, UserInDB)
    assert user.email == "user@example.com"
    assert cursor.query is not None
    assert "WHERE lower(email) = %s" in cursor.query
    assert cursor.params == ("user@example.com",)


def test_get_user_by_id_returns_typed_user(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor = FakeCursor(row=build_user_row())

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user = user_crud.get_user_by_id(7)

    assert isinstance(user, UserInDB)
    assert user.id == 1
    assert cursor.query is not None
    assert "WHERE id = %s" in cursor.query
    assert cursor.params == (7,)


def test_get_user_by_email_returns_none_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = FakeCursor(row=None)

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user = user_crud.get_user_by_email("user@example.com")

    assert user is None


def test_create_user_normalizes_email(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = UserCreate.model_construct(
        email="  USER@Example.COM  ",
        password="StrongPassword123!",
    )
    cursor = FakeCursor(row=build_user_row())

    monkeypatch.setattr(user_crud, "hash_password", lambda _: "hashed-password")
    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user_crud.create_user(payload)

    assert cursor.params is not None
    assert cursor.params[0] == "user@example.com"


def test_create_user_raises_if_no_row_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = UserCreate(email="user@example.com", password="StrongPassword123!")
    cursor = FakeCursor(row=None)

    monkeypatch.setattr(user_crud, "hash_password", lambda _: "hashed-password")
    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    with pytest.raises(RuntimeError):
        user_crud.create_user(payload)


def test_create_user_raises_on_duplicate_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = UserCreate(email="user@example.com", password="StrongPassword123!")
    cursor = FakeCursor(execute_error=UniqueViolation("duplicate key"))

    monkeypatch.setattr(user_crud, "hash_password", lambda _: "hashed-password")
    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    with pytest.raises(user_crud.UserAlreadyExistsError):
        user_crud.create_user(payload)


def test_record_successful_login_updates_timestamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = FakeCursor()

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user_crud.record_successful_login(7)

    assert cursor.query is not None
    assert "UPDATE users" in cursor.query
    assert "last_login_at = CURRENT_TIMESTAMP" in cursor.query
    assert cursor.params == (7,)


def test_record_successful_login_updates_hash_when_provided(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = FakeCursor()

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    user_crud.record_successful_login(7, "new-hash")

    assert cursor.query is not None
    assert "hashed_password = %s" in cursor.query
    assert cursor.params == ("new-hash", 7)


def test_record_successful_login_raises_if_no_user_is_updated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = FakeCursor(rowcount=0)

    monkeypatch.setattr(user_crud, "get_connection", lambda: FakeConnection(cursor))

    with pytest.raises(user_crud.UserWriteError):
        user_crud.record_successful_login(7)
