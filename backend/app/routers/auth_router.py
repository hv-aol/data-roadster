from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..auth import (
    SESSION_COOKIE_NAME,
    TOKEN_TTL_SECONDS,
    AuthenticatedUser,
    create_session_token,
    get_current_user,
    verify_user_credentials,
)
from ..schemas import LoginRequest, UserResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(req: LoginRequest, response: Response) -> dict[str, object]:
    user = verify_user_credentials(req.username, req.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token = create_session_token(user)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=TOKEN_TTL_SECONDS,
    )
    return {
        "user": UserResponse(user_name=user.user_name, desk_ids=user.desk_ids, role=user.role).model_dump(),
        "token": token,
    }


@router.post("/logout")
def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
def me(user: AuthenticatedUser = Depends(get_current_user)) -> UserResponse:
    return UserResponse(user_name=user.user_name, desk_ids=user.desk_ids, role=user.role)
