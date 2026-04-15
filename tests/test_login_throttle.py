from datetime import datetime, timedelta, timezone

from app.core.login_throttle import DatabaseLoginAttemptLimiter, LoginAttemptLimiter


def normalize_sql(query: str) -> str:
    return " ".join(query.split()).upper()


class FakeThrottleCursor:
    def __init__(self, storage: dict[str, dict[str, object | None]]) -> None:
        self._storage = storage
        self._row: dict[str, object | None] | None = None

    def __enter__(self) -> "FakeThrottleCursor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute(self, query: str, params: tuple[object, ...] | None = None) -> None:
        normalized_query = normalize_sql(query)

        if normalized_query.startswith("SELECT FAILURE_COUNT, FIRST_FAILED_AT, LOCKED_UNTIL"):
            key = str(params[0])
            stored_row = self._storage.get(key)
            self._row = None if stored_row is None else dict(stored_row)
            return

        if normalized_query.startswith("DELETE FROM LOGIN_ATTEMPT_LIMITS WHERE THROTTLE_KEY ="):
            key = str(params[0])
            self._storage.pop(key, None)
            self._row = None
            return

        if normalized_query.startswith("DELETE FROM LOGIN_ATTEMPT_LIMITS"):
            self._storage.clear()
            self._row = None
            return

        if normalized_query.startswith("INSERT INTO LOGIN_ATTEMPT_LIMITS"):
            key = str(params[0])
            self._storage[key] = {
                "failure_count": params[1],
                "first_failed_at": params[2],
                "locked_until": params[3],
            }
            self._row = None
            return

        raise AssertionError(f"Unexpected query: {query}")

    def fetchone(self) -> dict[str, object | None] | None:
        return self._row


class FakeThrottleConnection:
    def __init__(self, storage: dict[str, dict[str, object | None]]) -> None:
        self._storage = storage

    def __enter__(self) -> "FakeThrottleConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> FakeThrottleCursor:
        return FakeThrottleCursor(self._storage)


def test_login_attempt_limiter_locks_after_max_failures() -> None:
    now = {"value": 100.0}
    limiter = LoginAttemptLimiter(
        max_attempts=2,
        window_seconds=60,
        lockout_seconds=30,
        clock=lambda: now["value"],
    )

    assert limiter.record_failure("user@example.com") is None
    assert limiter.record_failure("user@example.com") == 30
    assert limiter.get_retry_after("user@example.com") == 30

    now["value"] = 131.0

    assert limiter.get_retry_after("user@example.com") is None


def test_login_attempt_limiter_reset_clears_block() -> None:
    now = {"value": 100.0}
    limiter = LoginAttemptLimiter(
        max_attempts=1,
        window_seconds=60,
        lockout_seconds=30,
        clock=lambda: now["value"],
    )

    assert limiter.record_failure("user@example.com") == 30

    limiter.reset("user@example.com")

    assert limiter.get_retry_after("user@example.com") is None


def test_database_login_attempt_limiter_locks_after_max_failures() -> None:
    now = {"value": datetime(2026, 4, 8, 12, 0, tzinfo=timezone.utc)}
    storage: dict[str, dict[str, object | None]] = {}
    limiter = DatabaseLoginAttemptLimiter(
        max_attempts=2,
        window_seconds=60,
        lockout_seconds=30,
        connection_factory=lambda: FakeThrottleConnection(storage),
        clock=lambda: now["value"],
    )

    assert limiter.record_failure("user@example.com") is None
    assert limiter.record_failure("user@example.com") == 30
    assert limiter.get_retry_after("user@example.com") == 30

    now["value"] = now["value"] + timedelta(seconds=31)

    assert limiter.get_retry_after("user@example.com") is None
    assert storage == {}


def test_database_login_attempt_limiter_reset_clears_state() -> None:
    now = {"value": datetime(2026, 4, 8, 12, 0, tzinfo=timezone.utc)}
    storage: dict[str, dict[str, object | None]] = {}
    limiter = DatabaseLoginAttemptLimiter(
        max_attempts=1,
        window_seconds=60,
        lockout_seconds=30,
        connection_factory=lambda: FakeThrottleConnection(storage),
        clock=lambda: now["value"],
    )

    assert limiter.record_failure("user@example.com") == 30

    limiter.reset("user@example.com")

    assert limiter.get_retry_after("user@example.com") is None
    assert storage == {}
