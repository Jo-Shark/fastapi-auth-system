from collections.abc import Iterable
from pathlib import Path

from app.db.database import close_connection_pool, get_connection

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
SCHEMA_MIGRATIONS_TABLE = "schema_migrations"


class MigrationError(RuntimeError):
    pass


def get_migration_files() -> list[Path]:
    return sorted(
        (path for path in MIGRATIONS_DIR.glob("*.sql") if path.is_file()),
        key=lambda path: path.name,
    )


def _ensure_schema_migrations_table(cur) -> None:
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA_MIGRATIONS_TABLE} (
            version TEXT PRIMARY KEY,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _get_applied_versions(cur) -> set[str]:
    cur.execute(f"SELECT version FROM {SCHEMA_MIGRATIONS_TABLE} ORDER BY version")
    return {row["version"] for row in cur.fetchall()}


def _read_migration_sql(migration_file: Path) -> str:
    try:
        migration_sql = migration_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationError(
            f"Failed to read migration file '{migration_file.name}'."
        ) from exc

    if not migration_sql.strip():
        raise MigrationError(f"Migration file '{migration_file.name}' is empty.")

    return migration_sql


def apply_migrations(*, migration_files: Iterable[Path] | None = None) -> list[str]:
    applied_versions: list[str] = []
    migration_file_list = (
        list(get_migration_files()) if migration_files is None else list(migration_files)
    )

    with get_connection() as conn:
        with conn.cursor() as cur:
            _ensure_schema_migrations_table(cur)
            existing_versions = _get_applied_versions(cur)

            for migration_file in migration_file_list:
                if migration_file.name in existing_versions:
                    continue

                cur.execute(_read_migration_sql(migration_file))
                cur.execute(
                    f"INSERT INTO {SCHEMA_MIGRATIONS_TABLE} (version) VALUES (%s)",
                    (migration_file.name,),
                )
                applied_versions.append(migration_file.name)

    return applied_versions


if __name__ == "__main__":
    try:
        applied = apply_migrations()
        if applied:
            print(f"Applied migrations: {', '.join(applied)}")
        else:
            print("No pending migrations.")
    finally:
        close_connection_pool()
