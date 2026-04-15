from psycopg.errors import UniqueViolation

from app.core.security import hash_password
from app.db.database import get_connection
from app.schemas.user_schema import UserCreate, UserInDB

USER_COLUMNS = """
    id,
    email,
    hashed_password,
    is_active,
    is_superuser,
    last_login_at,
    created_at,
    updated_at
"""


class UserAlreadyExistsError(Exception):
    pass


class UserWriteError(Exception):
    pass


def _parse_user(row: dict[str, object] | None) -> UserInDB | None:
    if row is None:
        return None
    return UserInDB.model_validate(row)


def get_user_by_email(email: str) -> UserInDB | None:
    normalized_email = email.strip().lower()

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {USER_COLUMNS} FROM users WHERE lower(email) = %s",
                (normalized_email,),
            )
            return _parse_user(cur.fetchone())


def get_user_by_id(user_id: int) -> UserInDB | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {USER_COLUMNS} FROM users WHERE id = %s",
                (user_id,),
            )
            return _parse_user(cur.fetchone())


def create_user(user_in: UserCreate) -> UserInDB:
    normalized_email = str(user_in.email).strip().lower()
    hashed_password = hash_password(user_in.password)

    with get_connection() as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    f"""
                    INSERT INTO users (email, hashed_password)
                    VALUES (%s, %s)
                    RETURNING {USER_COLUMNS}
                    """,
                    (normalized_email, hashed_password),
                )
            except UniqueViolation as exc:
                raise UserAlreadyExistsError from exc

            user = cur.fetchone()
            if user is None:
                raise RuntimeError("User insert did not return a row.")
            return UserInDB.model_validate(user)


def record_successful_login(user_id: int, hashed_password: str | None = None) -> None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            if hashed_password is None:
                cur.execute(
                    """
                    UPDATE users
                    SET last_login_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (user_id,),
                )
                if cur.rowcount != 1:
                    raise UserWriteError("Login update did not affect exactly one user.")
                return

            cur.execute(
                """
                UPDATE users
                SET
                    hashed_password = %s,
                    last_login_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (hashed_password, user_id),
            )
            if cur.rowcount != 1:
                raise UserWriteError("Login update did not affect exactly one user.")
