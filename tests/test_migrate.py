from pathlib import Path

import pytest

from app.db import migrate


class FakeCursor:
    def __init__(self, *, existing_versions: list[str] | None = None) -> None:
        self.existing_versions = existing_versions or []
        self.executions: list[tuple[str, tuple[str, ...] | None]] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute(self, query: str, params: tuple[str, ...] | None = None) -> None:
        self.executions.append((query, params))

    def fetchall(self) -> list[dict[str, str]]:
        return [{"version": version} for version in self.existing_versions]


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor

    def __enter__(self) -> "FakeConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> FakeCursor:
        return self._cursor


def normalize_sql(query: str) -> str:
    return " ".join(query.split())


class FakeMigrationFile:
    def __init__(
        self,
        name: str,
        *,
        sql: str = "",
        is_file: bool = True,
        read_error: OSError | None = None,
    ) -> None:
        self.name = name
        self._sql = sql
        self._is_file = is_file
        self._read_error = read_error

    def is_file(self) -> bool:
        return self._is_file

    def read_text(self, *, encoding: str) -> str:
        assert encoding == "utf-8"
        if self._read_error is not None:
            raise self._read_error
        return self._sql


class FakeMigrationsDir:
    def __init__(self, files: list[FakeMigrationFile]) -> None:
        self._files = files

    def glob(self, pattern: str) -> list[FakeMigrationFile]:
        assert pattern == "*.sql"
        return [file for file in self._files if file.name.endswith(".sql")]


@pytest.fixture
def fake_cursor(monkeypatch: pytest.MonkeyPatch) -> FakeCursor:
    cursor = FakeCursor()
    monkeypatch.setattr(migrate, "get_connection", lambda: FakeConnection(cursor))
    return cursor


def test_get_migration_files_returns_sorted_sql_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        migrate,
        "MIGRATIONS_DIR",
        FakeMigrationsDir(
            [
                FakeMigrationFile(
                    "002_add_index.sql",
                    sql="CREATE INDEX example_idx ON example (id)",
                ),
                FakeMigrationFile("README.txt", sql="ignore me", is_file=True),
                FakeMigrationFile(
                    "001_create_table.sql",
                    sql="CREATE TABLE example (id INT)",
                ),
                FakeMigrationFile("003_nested.sql", is_file=False),
            ]
        ),
    )

    migration_files = migrate.get_migration_files()

    assert [path.name for path in migration_files] == [
        "001_create_table.sql",
        "002_add_index.sql",
    ]


def test_apply_migrations_applies_only_pending_files(
    fake_cursor: FakeCursor,
) -> None:
    migration_1 = FakeMigrationFile(
        "001_create_table.sql",
        sql="CREATE TABLE example (id INT)",
    )
    migration_2 = FakeMigrationFile(
        "002_add_index.sql",
        sql="CREATE INDEX example_idx ON example (id)",
    )
    fake_cursor.existing_versions = ["001_create_table.sql"]

    applied = migrate.apply_migrations(migration_files=[migration_1, migration_2])

    assert applied == ["002_add_index.sql"]
    assert normalize_sql(fake_cursor.executions[0][0]).startswith(
        "CREATE TABLE IF NOT EXISTS schema_migrations"
    )
    assert fake_cursor.executions[1] == (
        f"SELECT version FROM {migrate.SCHEMA_MIGRATIONS_TABLE} ORDER BY version",
        None,
    )
    assert any(
        normalize_sql(query) == "CREATE INDEX example_idx ON example (id)"
        for query, _ in fake_cursor.executions
    )
    assert (
        f"INSERT INTO {migrate.SCHEMA_MIGRATIONS_TABLE} (version) VALUES (%s)",
        ("002_add_index.sql",),
    ) in fake_cursor.executions


def test_apply_migrations_returns_empty_list_when_everything_is_current(
    fake_cursor: FakeCursor,
) -> None:
    migration_1 = FakeMigrationFile(
        "001_create_table.sql",
        sql="CREATE TABLE example (id INT)",
    )
    fake_cursor.existing_versions = ["001_create_table.sql"]

    applied = migrate.apply_migrations(migration_files=[migration_1])

    assert applied == []
    assert not any(
        normalize_sql(query) == "CREATE TABLE example (id INT)"
        for query, _ in fake_cursor.executions
    )


def test_apply_migrations_returns_empty_list_when_no_files_exist(
    fake_cursor: FakeCursor,
) -> None:
    applied = migrate.apply_migrations(migration_files=[])

    assert applied == []
    assert len(fake_cursor.executions) == 2


def test_apply_migrations_rejects_empty_migration_file(
    fake_cursor: FakeCursor,
) -> None:
    empty_migration = FakeMigrationFile(
        "001_empty.sql",
        sql="  \n",
    )

    with pytest.raises(migrate.MigrationError) as exc_info:
        migrate.apply_migrations(migration_files=[empty_migration])

    assert str(exc_info.value) == "Migration file '001_empty.sql' is empty."


def test_apply_migrations_wraps_file_read_errors(
    fake_cursor: FakeCursor,
) -> None:
    migration_file = FakeMigrationFile(
        "001_create_table.sql",
        sql="CREATE TABLE example (id INT)",
        read_error=OSError("disk error"),
    )

    with pytest.raises(migrate.MigrationError) as exc_info:
        migrate.apply_migrations(migration_files=[migration_file])

    assert str(exc_info.value) == (
        "Failed to read migration file '001_create_table.sql'."
    )
