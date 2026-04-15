import pytest
from pydantic import ValidationError

from app.core.config import Settings


def build_settings_payload(**overrides: object) -> dict[str, object]:
    payload = {
        "SECRET_KEY": "x" * 32,
        "DB_NAME": "fastapi_db",
        "DB_USER": "fastapi_user",
        "DB_PASSWORD": "password",
        "DB_HOST": "localhost",
        "DB_PORT": 5432,
    }
    payload.update(overrides)
    return payload


def test_settings_allows_disabling_db_verification_on_startup() -> None:
    settings = Settings(
        _env_file=None,
        **build_settings_payload(),
        VERIFY_DB_ON_STARTUP=False,
    )

    assert settings.verify_db_on_startup is False


def test_settings_rejects_pool_min_size_greater_than_max() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            **build_settings_payload(),
            DB_POOL_MIN_SIZE=5,
            DB_POOL_MAX_SIZE=4,
        )


def test_settings_defaults_to_disabling_tls_for_local_database_hosts() -> None:
    settings = Settings(
        _env_file=None,
        **build_settings_payload(),
    )

    assert settings.db_sslmode_value == "disable"


def test_settings_defaults_to_requiring_tls_for_remote_database_hosts() -> None:
    settings = Settings(
        _env_file=None,
        **build_settings_payload(DB_HOST="db.example.com"),
    )

    assert settings.db_sslmode_value == "require"


def test_settings_requires_root_cert_for_server_verification_modes() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            **build_settings_payload(DB_HOST="db.example.com"),
            DB_SSLMODE="verify-full",
        )


def test_settings_requires_client_cert_and_key_together() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            **build_settings_payload(),
            DB_SSLCERT="client.crt",
        )
