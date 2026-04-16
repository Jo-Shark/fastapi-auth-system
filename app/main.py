from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

from app.core.config import settings
from app.db.database import check_connection, close_connection_pool
from app.routers.router_auth import router_auth
from app.routers.router_user import router_user


def verify_database_connection() -> None:
    check_connection()


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        if settings.verify_db_on_startup:
            verify_database_connection()
        yield
    finally:
        close_connection_pool()


app = FastAPI(title="FastAPI Auth System", lifespan=lifespan)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def readiness_check() -> dict[str, str]:
    try:
        check_connection()
    except (PsycopgError, PoolTimeout, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable.",
        ) from exc

    return {"status": "ok"}


app.include_router(router_auth)
app.include_router(router_user)
