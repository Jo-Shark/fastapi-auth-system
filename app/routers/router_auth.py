import logging

from fastapi import APIRouter, HTTPException, Request, status
from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

from app.core.config import settings
from app.core.login_throttle import login_attempt_limiter
from app.core.security import (
    create_access_token,
    DUMMY_PASSWORD_HASH,
    get_access_token_expires_in,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.crud.user import (
    UserAlreadyExistsError,
    UserWriteError,
    create_user,
    get_user_by_email,
    record_successful_login,
)
from app.schemas.auth_schema import LoginRequest, TokenResponse
from app.schemas.user_schema import UserCreate, UserPublic

router_auth = APIRouter(prefix="/auth", tags=["Auth"])
logger = logging.getLogger(__name__)
INVALID_CREDENTIALS_DETAIL = "Invalid email or password."
DATABASE_UNAVAILABLE_DETAIL = "Database is unavailable."
LOGIN_THROTTLED_DETAIL = "Too many login attempts. Please try again later."


def _database_unavailable_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=DATABASE_UNAVAILABLE_DETAIL,
    )


def _invalid_credentials_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=INVALID_CREDENTIALS_DETAIL,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _build_rate_limit_keys(client_host: str, email: str) -> tuple[str, str]:
    return (f"ip:{client_host}", f"email:{email}")


def _rate_limit_keys(request: Request, email: str) -> tuple[str, str]:
    return _build_rate_limit_keys(_resolve_client_host(request), email)


def _resolve_client_host(request: Request) -> str:
    if settings.trust_proxy_headers_for_login:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        if forwarded_for:
            forwarded_client = forwarded_for.split(",")[0].strip()
            if forwarded_client:
                return forwarded_client

        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip

    if request.client is not None and request.client.host:
        return request.client.host

    return "unknown"


def _too_many_login_attempts_exception(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=LOGIN_THROTTLED_DETAIL,
        headers={"Retry-After": str(retry_after)},
    )


def _get_retry_after(rate_limit_keys: tuple[str, str]) -> int | None:
    retry_afters = [
        retry_after
        for key in rate_limit_keys
        if (retry_after := login_attempt_limiter.get_retry_after(key)) is not None
    ]
    if not retry_afters:
        return None
    return max(retry_afters)


def _record_failed_attempt(rate_limit_keys: tuple[str, str]) -> int | None:
    retry_afters = [
        retry_after
        for key in rate_limit_keys
        if (retry_after := login_attempt_limiter.record_failure(key)) is not None
    ]
    if not retry_afters:
        return None
    return max(retry_afters)


def _reset_rate_limit_keys(
    rate_limit_keys: tuple[str, str],
    *,
    email: str,
    client_host: str,
) -> None:
    for key in rate_limit_keys:
        try:
            login_attempt_limiter.reset(key)
        except (PsycopgError, PoolTimeout):
            logger.warning(
                "Failed to reset login throttle state for email=%s client_host=%s",
                email,
                client_host,
                extra={"auth_email": email, "client_host": client_host},
            )


@router_auth.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
)
def register_user(payload: UserCreate) -> UserPublic:
    try:
        user = create_user(payload)
    except UserAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with that email already exists.",
        ) from exc
    except (PsycopgError, PoolTimeout, UserWriteError) as exc:
        raise _database_unavailable_exception() from exc

    return UserPublic.model_validate(user)


@router_auth.post("/login", response_model=TokenResponse)
def login_user(payload: LoginRequest, request: Request) -> TokenResponse:
    client_host = _resolve_client_host(request)
    rate_limit_keys = _build_rate_limit_keys(client_host, payload.email)

    try:
        retry_after = _get_retry_after(rate_limit_keys)
    except (PsycopgError, PoolTimeout) as exc:
        raise _database_unavailable_exception() from exc

    if retry_after is not None:
        logger.warning(
            "Login throttled for email=%s client_host=%s retry_after=%s",
            payload.email,
            client_host,
            retry_after,
            extra={
                "auth_email": payload.email,
                "client_host": client_host,
                "retry_after": retry_after,
            },
        )
        raise _too_many_login_attempts_exception(retry_after)

    try:
        user = get_user_by_email(payload.email)
    except (PsycopgError, PoolTimeout) as exc:
        raise _database_unavailable_exception() from exc

    if user is None:
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        valid_password = False
    else:
        valid_password = verify_password(payload.password, user.hashed_password)

    if not valid_password:
        try:
            retry_after = _record_failed_attempt(rate_limit_keys)
        except (PsycopgError, PoolTimeout) as exc:
            raise _database_unavailable_exception() from exc

        logger.warning(
            "Failed login attempt for email=%s client_host=%s",
            payload.email,
            client_host,
            extra={"auth_email": payload.email, "client_host": client_host},
        )

        if retry_after is not None:
            logger.warning(
                "Login throttled for email=%s client_host=%s retry_after=%s",
                payload.email,
                client_host,
                retry_after,
                extra={
                    "auth_email": payload.email,
                    "client_host": client_host,
                    "retry_after": retry_after,
                },
            )
            raise _too_many_login_attempts_exception(retry_after)

        raise _invalid_credentials_exception()

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user.",
        )

    refreshed_hash = None
    if password_needs_rehash(user.hashed_password):
        refreshed_hash = hash_password(payload.password)

    try:
        record_successful_login(user.id, refreshed_hash)
    except (PsycopgError, PoolTimeout, UserWriteError) as exc:
        raise _database_unavailable_exception() from exc

    token = create_access_token(
        subject=str(user.id),
        email=user.email,
        is_superuser=user.is_superuser,
    )
    # A stale throttle record is safer than failing a successful login response.
    _reset_rate_limit_keys(
        rate_limit_keys,
        email=payload.email,
        client_host=client_host,
    )
    logger.info(
        "Successful login for user_id=%s email=%s client_host=%s",
        user.id,
        user.email,
        client_host,
        extra={
            "user_id": user.id,
            "auth_email": user.email,
            "client_host": client_host,
        },
    )

    return TokenResponse(
        access_token=token,
        expires_in=get_access_token_expires_in(),
    )
