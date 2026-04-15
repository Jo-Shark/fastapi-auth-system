import logging
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError
from psycopg_pool import PoolTimeout
from starlette.requests import Request

import app.main as main_module
import app.routers.router_auth as router_auth
from app.core.login_throttle import LoginAttemptLimiter
from app.schemas.user_schema import UserInDB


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


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)
    monkeypatch.setattr(
        router_auth,
        "login_attempt_limiter",
        LoginAttemptLimiter(
            max_attempts=5,
            window_seconds=300,
            lockout_seconds=900,
        ),
    )

    with TestClient(main_module.app) as test_client:
        yield test_client

    main_module.app.dependency_overrides.clear()


def test_register_user_success(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(router_auth, "create_user", lambda _: build_user())

    response = client.post(
        "/auth/register",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 201
    assert response.json()["email"] == "user@example.com"
    assert "hashed_password" not in response.json()


def test_register_user_duplicate_email(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_create_user(_: object) -> UserInDB:
        raise router_auth.UserAlreadyExistsError

    monkeypatch.setattr(router_auth, "create_user", fake_create_user)

    response = client.post(
        "/auth/register",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "A user with that email already exists."


def test_register_user_returns_503_when_database_is_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_create_user(_: object) -> UserInDB:
        raise OperationalError("DB down")

    monkeypatch.setattr(router_auth, "create_user", fake_create_user)

    response = client.post(
        "/auth/register",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_register_user_returns_503_when_connection_pool_times_out(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_create_user(_: object) -> UserInDB:
        raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(router_auth, "create_user", fake_create_user)

    response = client.post(
        "/auth/register",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_login_user_success(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_user = build_user()
    recorded_login: dict[str, object] = {}

    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: db_user)
    monkeypatch.setattr(router_auth, "verify_password", lambda *_: True)
    monkeypatch.setattr(router_auth, "password_needs_rehash", lambda _: False)
    monkeypatch.setattr(
        router_auth,
        "record_successful_login",
        lambda user_id, refreshed_hash: recorded_login.update(
            {"user_id": user_id, "refreshed_hash": refreshed_hash}
        ),
    )
    monkeypatch.setattr(router_auth, "create_access_token", lambda *_, **__: "token")
    monkeypatch.setattr(router_auth, "get_access_token_expires_in", lambda: 3600)

    with caplog.at_level(logging.INFO, logger=router_auth.logger.name):
        response = client.post(
            "/auth/login",
            json={"email": "user@example.com", "password": "StrongPassword1!"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "access_token": "token",
        "token_type": "bearer",
        "expires_in": 3600,
    }
    assert recorded_login == {"user_id": 1, "refreshed_hash": None}
    assert any("Successful login" in record.getMessage() for record in caplog.records)


def test_login_user_rejects_invalid_credentials(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: dict[str, str] = {}

    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: None)
    monkeypatch.setattr(
        router_auth,
        "verify_password",
        lambda password, hashed_password: captured.update(
            {"password": password, "hashed_password": hashed_password}
        )
        or False,
    )

    with caplog.at_level(logging.WARNING, logger=router_auth.logger.name):
        response = client.post(
            "/auth/login",
            json={"email": "user@example.com", "password": "StrongPassword1!"},
        )

    assert captured == {
        "password": "StrongPassword1!",
        "hashed_password": router_auth.DUMMY_PASSWORD_HASH,
    }
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert any("Failed login attempt" in record.getMessage() for record in caplog.records)


def test_login_user_returns_503_when_rate_limit_lookup_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingLimiter:
        def get_retry_after(self, _: str) -> int | None:
            raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(router_auth, "login_attempt_limiter", FailingLimiter())

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_login_user_returns_503_when_rate_limit_record_failure_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingLimiter:
        def get_retry_after(self, _: str) -> int | None:
            return None

        def record_failure(self, _: str) -> int | None:
            raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(router_auth, "login_attempt_limiter", FailingLimiter())
    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: None)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_login_user_rejects_inactive_user(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        router_auth,
        "get_user_by_email",
        lambda _: build_user(is_active=False),
    )
    monkeypatch.setattr(router_auth, "verify_password", lambda *_: True)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Inactive user."


def test_login_user_returns_429_when_rate_limited(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    limiter = LoginAttemptLimiter(
        max_attempts=1,
        window_seconds=60,
        lockout_seconds=30,
    )
    monkeypatch.setattr(router_auth, "login_attempt_limiter", limiter)
    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: None)

    with caplog.at_level(logging.WARNING, logger=router_auth.logger.name):
        response = client.post(
            "/auth/login",
            json={"email": "user@example.com", "password": "StrongPassword1!"},
        )

    assert response.status_code == 429
    assert response.json()["detail"] == "Too many login attempts. Please try again later."
    assert response.headers["Retry-After"] == "30"
    assert any("Login throttled" in record.getMessage() for record in caplog.records)


def test_login_user_returns_503_when_database_is_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_get_user_by_email(_: str) -> UserInDB | None:
        raise OperationalError("DB down")

    monkeypatch.setattr(router_auth, "get_user_by_email", fake_get_user_by_email)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_login_user_returns_503_when_connection_pool_times_out(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_get_user_by_email(_: str) -> UserInDB | None:
        raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(router_auth, "get_user_by_email", fake_get_user_by_email)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_rate_limit_key_uses_forwarded_for_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(router_auth.settings, "trust_proxy_headers_for_login", True)
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/login",
            "query_string": b"",
            "headers": [(b"x-forwarded-for", b"203.0.113.10, 10.0.0.1")],
            "client": ("10.0.0.1", 12345),
        }
    )

    rate_limit_keys = router_auth._rate_limit_keys(request, "user@example.com")

    assert rate_limit_keys == ("ip:203.0.113.10", "email:user@example.com")


def test_login_user_rehashes_password_when_needed(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_hash_password(password: str) -> str:
        captured["hashed_password_input"] = password
        return "new-hash"

    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: build_user())
    monkeypatch.setattr(router_auth, "verify_password", lambda *_: True)
    monkeypatch.setattr(router_auth, "password_needs_rehash", lambda _: True)
    monkeypatch.setattr(router_auth, "hash_password", fake_hash_password)
    monkeypatch.setattr(
        router_auth,
        "record_successful_login",
        lambda user_id, refreshed_hash: captured.update(
            {"user_id": user_id, "refreshed_hash": refreshed_hash}
        ),
    )
    monkeypatch.setattr(router_auth, "create_access_token", lambda *_, **__: "token")
    monkeypatch.setattr(router_auth, "get_access_token_expires_in", lambda: 3600)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 200
    assert captured == {
        "hashed_password_input": "StrongPassword1!",
        "user_id": 1,
        "refreshed_hash": "new-hash",
    }


def test_login_user_ignores_rate_limit_reset_failures_after_success(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ResetFailingLimiter:
        def get_retry_after(self, _: str) -> int | None:
            return None

        def record_failure(self, _: str) -> int | None:
            return None

        def reset(self, _: str) -> None:
            raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(router_auth, "login_attempt_limiter", ResetFailingLimiter())
    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: build_user())
    monkeypatch.setattr(router_auth, "verify_password", lambda *_: True)
    monkeypatch.setattr(router_auth, "password_needs_rehash", lambda _: False)
    monkeypatch.setattr(router_auth, "record_successful_login", lambda *_: None)
    monkeypatch.setattr(router_auth, "create_access_token", lambda *_, **__: "token")
    monkeypatch.setattr(router_auth, "get_access_token_expires_in", lambda: 3600)

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "access_token": "token",
        "token_type": "bearer",
        "expires_in": 3600,
    }


def test_login_user_returns_503_when_login_update_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(router_auth, "get_user_by_email", lambda _: build_user())
    monkeypatch.setattr(router_auth, "verify_password", lambda *_: True)
    monkeypatch.setattr(router_auth, "password_needs_rehash", lambda _: False)

    def fake_record_successful_login(_: int, __: str | None) -> None:
        raise router_auth.UserWriteError("Missing row")

    monkeypatch.setattr(
        router_auth,
        "record_successful_login",
        fake_record_successful_login,
    )

    response = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword1!"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."
