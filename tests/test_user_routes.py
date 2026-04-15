from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.core.dependencies import get_current_user
from app.schemas.user_schema import CurrentUser


def build_current_user() -> CurrentUser:
    now = datetime.now(timezone.utc)
    return CurrentUser(
        id=1,
        email="user@example.com",
        is_active=True,
        is_superuser=False,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)

    with TestClient(main_module.app) as test_client:
        yield test_client

    main_module.app.dependency_overrides.clear()


def test_read_current_user_requires_authentication(client: TestClient) -> None:
    response = client.get("/users/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Could not validate credentials."
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_read_current_user_success(client: TestClient) -> None:
    current_user = build_current_user()
    main_module.app.dependency_overrides[get_current_user] = lambda: current_user

    response = client.get("/users/me")

    assert response.status_code == 200
    assert response.json()["id"] == 1
    assert response.json()["email"] == "user@example.com"
