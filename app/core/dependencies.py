from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

from app.core.security import decode_access_token
from app.crud.user import get_user_by_id
from app.schemas.user_schema import CurrentUser, UserInDB

bearer_scheme = HTTPBearer(auto_error=False)
UserByIdLoader = Callable[[int], UserInDB | None]
CredentialsDependency = Annotated[
    HTTPAuthorizationCredentials | None,
    Depends(bearer_scheme),
]


def get_user_by_id_loader() -> UserByIdLoader:
    return get_user_by_id


UserLoaderDependency = Annotated[
    UserByIdLoader | None,
    Depends(get_user_by_id_loader),
]


def get_current_user(
    credentials: CredentialsDependency = None,
    user_loader: UserLoaderDependency = None,
) -> CurrentUser:
    """
    Extract and validate current user from a JWT access token.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    database_exception = HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Database is unavailable.",
    )

    if credentials is None:
        raise credentials_exception

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.user_id
    except (JWTError, TypeError, ValueError) as exc:
        raise credentials_exception from exc

    load_user = user_loader or get_user_by_id
    try:
        user = load_user(user_id)
    except (PsycopgError, PoolTimeout) as exc:
        raise database_exception from exc

    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user.",
        )

    return CurrentUser.model_validate(user)
