from app.core.config import Settings
from app.db import database


def build_settings_payload(**overrides: object) -> dict[str, object]:
    payload = {
        "SECRET_KEY": "x" * 32,
        "DB_NAME": "fastapi_db",
        "DB_USER": "fastapi_user",
        "DB_PASSWORD": "password",
        "DB_HOST": "db.example.com",
        "DB_PORT": 5432,
    }
    payload.update(overrides)
    return payload


def test_get_connection_kwargs_include_tls_settings(
    monkeypatch,
) -> None:
    settings = Settings(
        _env_file=None,
        **build_settings_payload(),
        DB_SSLMODE="verify-full",
        DB_SSLROOTCERT="ca.pem",
        DB_SSLCERT="client.crt",
        DB_SSLKEY="client.key",
    )
    monkeypatch.setattr(database, "settings", settings)

    kwargs = database._get_connection_kwargs()

    assert kwargs["sslmode"] == "verify-full"
    assert kwargs["sslrootcert"] == "ca.pem"
    assert kwargs["sslcert"] == "client.crt"
    assert kwargs["sslkey"] == "client.key"


def test_get_connection_kwargs_disable_tls_for_local_hosts_by_default(
    monkeypatch,
) -> None:
    settings = Settings(
        _env_file=None,
        **build_settings_payload(DB_HOST="localhost"),
    )
    monkeypatch.setattr(database, "settings", settings)

    kwargs = database._get_connection_kwargs()

    assert kwargs["sslmode"] == "disable"


def test_get_connection_pool_reuses_existing_pool_and_opens_closed_pool(
    monkeypatch,
) -> None:
    class FakePool:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.closed = True
            self.open_calls: list[tuple[bool, int]] = []

        def open(self, *, wait: bool, timeout: int) -> None:
            self.open_calls.append((wait, timeout))
            self.closed = False

    monkeypatch.setattr(database, "connection_pool", None)
    monkeypatch.setattr(database, "ConnectionPool", FakePool)

    first_pool = database.get_connection_pool()
    second_pool = database.get_connection_pool()

    assert first_pool is second_pool
    assert first_pool.kwargs["min_size"] == database.settings.db_pool_min_size
    assert first_pool.kwargs["max_size"] == database.settings.db_pool_max_size
    assert first_pool.open_calls == [(True, database.settings.db_pool_timeout_seconds)]


def test_close_connection_pool_closes_pool_and_clears_global(
    monkeypatch,
) -> None:
    class FakePool:
        def __init__(self) -> None:
            self.closed = False
            self.close_calls: list[int] = []

        def close(self, *, timeout: int) -> None:
            self.close_calls.append(timeout)
            self.closed = True

    pool = FakePool()
    monkeypatch.setattr(database, "connection_pool", pool)

    database.close_connection_pool()

    assert pool.close_calls == [database.settings.db_pool_timeout_seconds]
    assert database.connection_pool is None
