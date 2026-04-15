import hashlib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from math import ceil
from threading import Lock
from time import monotonic
from typing import Protocol

from app.core.config import settings
from app.db.database import get_connection

LOGIN_THROTTLE_TABLE = "login_attempt_limits"


@dataclass
class LoginAttemptState:
    failures: deque[float] = field(default_factory=deque)
    locked_until: float | None = None


@dataclass(frozen=True)
class PersistedLoginAttemptState:
    failure_count: int = 0
    first_failed_at: datetime | None = None
    locked_until: datetime | None = None


class LoginThrottleBackend(Protocol):
    def get_retry_after(self, key: str) -> int | None: ...

    def record_failure(self, key: str) -> int | None: ...

    def reset(self, key: str) -> None: ...

    def clear(self) -> None: ...


class LoginAttemptLimiter:
    def __init__(
        self,
        *,
        max_attempts: int,
        window_seconds: int,
        lockout_seconds: int,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lockout_seconds = lockout_seconds
        self._clock = clock
        self._lock = Lock()
        self._states: dict[str, LoginAttemptState] = {}

    def get_retry_after(self, key: str) -> int | None:
        with self._lock:
            return self._get_retry_after_locked(key, now=self._clock())

    def record_failure(self, key: str) -> int | None:
        with self._lock:
            now = self._clock()
            retry_after = self._get_retry_after_locked(key, now=now)
            if retry_after is not None:
                return retry_after

            state = self._states.setdefault(key, LoginAttemptState())
            state.failures.append(now)
            self._prune_failures(state, now)

            if len(state.failures) < self._max_attempts:
                return None

            state.failures.clear()
            state.locked_until = now + self._lockout_seconds
            return self._lockout_seconds

    def reset(self, key: str) -> None:
        with self._lock:
            self._states.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._states.clear()

    def _get_retry_after_locked(self, key: str, *, now: float) -> int | None:
        state = self._states.get(key)
        if state is None:
            return None

        self._prune_failures(state, now)

        if state.locked_until is None:
            self._drop_empty_state(key, state)
            return None

        if state.locked_until <= now:
            state.locked_until = None
            self._drop_empty_state(key, state)
            return None

        return ceil(state.locked_until - now)

    def _prune_failures(self, state: LoginAttemptState, now: float) -> None:
        cutoff = now - self._window_seconds
        while state.failures and state.failures[0] <= cutoff:
            state.failures.popleft()

    def _drop_empty_state(self, key: str, state: LoginAttemptState) -> None:
        if not state.failures and state.locked_until is None:
            self._states.pop(key, None)


class DatabaseLoginAttemptLimiter:
    def __init__(
        self,
        *,
        max_attempts: int,
        window_seconds: int,
        lockout_seconds: int,
        connection_factory: Callable[[], object] = get_connection,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lockout_seconds = lockout_seconds
        self._connection_factory = connection_factory
        self._clock = clock or self._utcnow

    def get_retry_after(self, key: str) -> int | None:
        now = self._clock()
        key_hash = self._hash_key(key)

        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                state = self._fetch_state(cur, key_hash, for_update=False)
                normalized_state = self._normalize_state(state, now=now)

                if normalized_state is None:
                    if state is not None:
                        self._delete_state(cur, key_hash)
                    return None

                if normalized_state != state:
                    self._upsert_state(cur, key_hash, normalized_state)

                if normalized_state.locked_until is None:
                    return None

                return ceil((normalized_state.locked_until - now).total_seconds())

    def record_failure(self, key: str) -> int | None:
        now = self._clock()
        key_hash = self._hash_key(key)

        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                state = self._fetch_state(cur, key_hash, for_update=True)
                normalized_state = self._normalize_state(state, now=now)

                if normalized_state is not None and normalized_state.locked_until is not None:
                    return ceil((normalized_state.locked_until - now).total_seconds())

                failure_count = 1
                first_failed_at = now
                if normalized_state is not None:
                    failure_count = normalized_state.failure_count + 1
                    first_failed_at = normalized_state.first_failed_at or now

                if failure_count >= self._max_attempts:
                    locked_until = now + timedelta(seconds=self._lockout_seconds)
                    self._upsert_state(
                        cur,
                        key_hash,
                        PersistedLoginAttemptState(locked_until=locked_until),
                    )
                    return self._lockout_seconds

                self._upsert_state(
                    cur,
                    key_hash,
                    PersistedLoginAttemptState(
                        failure_count=failure_count,
                        first_failed_at=first_failed_at,
                    ),
                )
                return None

    def reset(self, key: str) -> None:
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                self._delete_state(cur, self._hash_key(key))

    def clear(self) -> None:
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(f"DELETE FROM {LOGIN_THROTTLE_TABLE}")

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _hash_key(key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def _fetch_state(
        self,
        cur,
        key_hash: str,
        *,
        for_update: bool,
    ) -> PersistedLoginAttemptState | None:
        query = f"""
            SELECT failure_count, first_failed_at, locked_until
            FROM {LOGIN_THROTTLE_TABLE}
            WHERE throttle_key = %s
        """
        if for_update:
            query += " FOR UPDATE"

        cur.execute(query, (key_hash,))
        row = cur.fetchone()
        if row is None:
            return None

        return PersistedLoginAttemptState(
            failure_count=int(row["failure_count"]),
            first_failed_at=row["first_failed_at"],
            locked_until=row["locked_until"],
        )

    def _normalize_state(
        self,
        state: PersistedLoginAttemptState | None,
        *,
        now: datetime,
    ) -> PersistedLoginAttemptState | None:
        if state is None:
            return None

        failure_count = state.failure_count
        first_failed_at = state.first_failed_at
        locked_until = state.locked_until

        if locked_until is not None and locked_until <= now:
            locked_until = None

        if first_failed_at is not None and first_failed_at <= (
            now - timedelta(seconds=self._window_seconds)
        ):
            failure_count = 0
            first_failed_at = None

        normalized_state = PersistedLoginAttemptState(
            failure_count=failure_count,
            first_failed_at=first_failed_at,
            locked_until=locked_until,
        )

        if (
            normalized_state.failure_count == 0
            and normalized_state.first_failed_at is None
            and normalized_state.locked_until is None
        ):
            return None

        return normalized_state

    def _upsert_state(
        self,
        cur,
        key_hash: str,
        state: PersistedLoginAttemptState,
    ) -> None:
        cur.execute(
            f"""
            INSERT INTO {LOGIN_THROTTLE_TABLE} (
                throttle_key,
                failure_count,
                first_failed_at,
                locked_until,
                updated_at
            )
            VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (throttle_key) DO UPDATE
            SET
                failure_count = EXCLUDED.failure_count,
                first_failed_at = EXCLUDED.first_failed_at,
                locked_until = EXCLUDED.locked_until,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                key_hash,
                state.failure_count,
                state.first_failed_at,
                state.locked_until,
            ),
        )

    def _delete_state(self, cur, key_hash: str) -> None:
        cur.execute(
            f"DELETE FROM {LOGIN_THROTTLE_TABLE} WHERE throttle_key = %s",
            (key_hash,),
        )


def create_login_attempt_limiter() -> LoginThrottleBackend:
    limiter_kwargs = {
        "max_attempts": settings.max_failed_login_attempts,
        "window_seconds": settings.failed_login_window_seconds,
        "lockout_seconds": settings.login_lockout_seconds,
    }
    if settings.login_throttle_backend == "memory":
        return LoginAttemptLimiter(**limiter_kwargs)
    return DatabaseLoginAttemptLimiter(**limiter_kwargs)


login_attempt_limiter = create_login_attempt_limiter()
