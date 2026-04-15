import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

import app.main as main_module


def test_health_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)

    with TestClient(main_module.app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_app_startup_verifies_database_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"count": 0}

    monkeypatch.setattr(main_module.settings, "verify_db_on_startup", True)
    monkeypatch.setattr(
        main_module,
        "verify_database_connection",
        lambda: calls.__setitem__("count", calls["count"] + 1),
    )

    with TestClient(main_module.app):
        pass

    assert calls["count"] == 1


def test_app_startup_skips_database_verification_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module.settings, "verify_db_on_startup", False)

    def fail_if_called() -> None:
        raise AssertionError("verify_database_connection should not be called")

    monkeypatch.setattr(main_module, "verify_database_connection", fail_if_called)

    with TestClient(main_module.app) as client:
        response = client.get("/health")

    assert response.status_code == 200


def test_readiness_check_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)
    monkeypatch.setattr(main_module, "check_connection", lambda: None)

    with TestClient(main_module.app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_check_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)

    def fake_check_connection() -> None:
        raise OperationalError("DB down")

    monkeypatch.setattr(main_module, "check_connection", fake_check_connection)

    with TestClient(main_module.app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_readiness_check_returns_503_on_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)

    def fake_check_connection() -> None:
        raise RuntimeError("Health query returned no row")

    monkeypatch.setattr(main_module, "check_connection", fake_check_connection)

    with TestClient(main_module.app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."


def test_readiness_check_returns_503_on_pool_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module, "verify_database_connection", lambda: None)

    def fake_check_connection() -> None:
        raise PoolTimeout("Pool exhausted")

    monkeypatch.setattr(main_module, "check_connection", fake_check_connection)

    with TestClient(main_module.app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."
