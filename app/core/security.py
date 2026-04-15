from datetime import datetime, timedelta, timezone
import warnings
from typing import Callable, TypeVar

from jose import JWTError, jwt
from passlib.context import CryptContext
from passlib.exc import UnknownHashError
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.auth_schema import TokenPayload

_ARGON2_VERSION_WARNING = (
    r"Accessing argon2\.__version__ is deprecated and will be removed.*"
)
_T = TypeVar("_T")

pwd_context: CryptContext = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__memory_cost=102400,
    argon2__time_cost=2,
    argon2__parallelism=8,
)


def _run_with_argon2_warning_suppressed(operation: Callable[[], _T]) -> _T:
    # Passlib 1.7.x still probes argon2-cffi via argon2.__version__, which now
    # emits a deprecation warning. Suppress only that known dependency warning.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=_ARGON2_VERSION_WARNING,
            category=DeprecationWarning,
        )
        return operation()


def hash_password(password: str) -> str:
    return _run_with_argon2_warning_suppressed(lambda: pwd_context.hash(password))


# Reuse a valid Argon2 hash when a login email is missing so password verification
# still follows the normal slow path and does not leak account existence via timing.
DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=102400,t=2,p=8$8N57D2EshdAaAwAgRCgFYA$"
    "H+jPZ5xsSxeFGtsi7z55LYnEJlA/l9krF/IY7xdgfVA"
)


def verify_password(password: str, hashed_password: str | None) -> bool:
    try:
        return _run_with_argon2_warning_suppressed(
            lambda: pwd_context.verify(password, hashed_password)
        )
    except (TypeError, UnknownHashError, ValueError):
        return False


def password_needs_rehash(hashed_password: str | None) -> bool:
    try:
        return _run_with_argon2_warning_suppressed(
            lambda: pwd_context.needs_update(hashed_password)
        )
    except (TypeError, UnknownHashError, ValueError):
        return False


def _resolve_access_token_lifetime(
    expire_delta: timedelta | None = None,
) -> timedelta:
    return expire_delta or timedelta(minutes=settings.access_token_expire_minutes)


def get_access_token_expires_in(expire_delta: timedelta | None = None) -> int:
    return int(_resolve_access_token_lifetime(expire_delta).total_seconds())


def create_access_token(
    *,
    subject: str,
    email: str | None = None,
    is_superuser: bool = False,
    expire_delta: timedelta | None = None,
) -> str:
    if not subject:
        raise ValueError("Access token subject must be provided.")

    issued_at = datetime.now(timezone.utc)
    expire = issued_at + _resolve_access_token_lifetime(expire_delta)

    to_encode = {
        "sub": subject,
        "is_superuser": is_superuser,
        "iat": issued_at,
        "exp": expire,
        "token_type": "access",
    }
    if email is not None:
        to_encode["email"] = email

    return jwt.encode(
        to_encode,
        settings.secret_key_value,
        algorithm=settings.algorithm,
    )


def decode_access_token(token: str) -> TokenPayload:
    try:
        payload = jwt.decode(
            token,
            settings.secret_key_value,
            algorithms=[settings.algorithm],
        )
        if payload.get("token_type") != "access":
            raise JWTError("Invalid token type.")
        return TokenPayload.model_validate(payload)
    except (JWTError, ValidationError, TypeError, ValueError) as exc:
        raise JWTError("Invalid access token.") from exc
