from fastapi import APIRouter, Depends

from app.core.dependencies import get_current_user
from app.schemas.user_schema import CurrentUser

router_user = APIRouter(prefix="/users", tags=["Users"])


@router_user.get("/me", response_model=CurrentUser)
def read_current_user(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    return current_user
