from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from threading import Lock

from app.core.config import settings

connection_pool: ConnectionPool[Connection] | None = None
connection_pool_lock = Lock()


def _get_connection_kwargs() -> dict[str, object]:
    connection_kwargs: dict[str, object] = {
        "dbname": settings.db_name,
        "user": settings.db_user,
        "password": settings.db_password_value,
        "host": settings.db_host,
        "port": settings.db_port,
        "connect_timeout": settings.db_connect_timeout_seconds,
        "application_name": settings.db_application_name,
        "row_factory": dict_row,
        "sslmode": settings.db_sslmode_value,
    }

    if settings.db_sslrootcert is not None:
        connection_kwargs["sslrootcert"] = settings.db_sslrootcert
    if settings.db_sslcert is not None:
        connection_kwargs["sslcert"] = settings.db_sslcert
    if settings.db_sslkey is not None:
        connection_kwargs["sslkey"] = settings.db_sslkey

    return connection_kwargs


def get_connection_pool() -> ConnectionPool[Connection]:
    global connection_pool

    if connection_pool is None:
        with connection_pool_lock:
            if connection_pool is None:
                connection_pool = ConnectionPool(
                    kwargs=_get_connection_kwargs(),
                    min_size=settings.db_pool_min_size,
                    max_size=settings.db_pool_max_size,
                    timeout=settings.db_pool_timeout_seconds,
                    name=settings.db_application_name,
                    open=False,
                )

    pool = connection_pool
    if pool.closed:
        with connection_pool_lock:
            pool = connection_pool
            if pool is None:
                return get_connection_pool()
            if pool.closed:
                pool.open(
                    wait=True,
                    timeout=settings.db_pool_timeout_seconds,
                )

    return pool


def get_connection():
    return get_connection_pool().connection(timeout=settings.db_pool_timeout_seconds)


def close_connection_pool() -> None:
    global connection_pool

    with connection_pool_lock:
        pool = connection_pool
        connection_pool = None

    if pool is None:
        return

    if not pool.closed:
        pool.close(timeout=settings.db_pool_timeout_seconds)


def check_connection():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok")
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("Database health query did not return a row.")
            return row


if __name__ == "__main__":
    try:
        result = check_connection()
        print(f"connection works fine {result}")
    except Exception as error:
        print(f"something went wrong with connection {error}")
