from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas import ChangePasswordRequest, TokenResponse, UserCreate, UserResponse
from app.services.auth_service import (
    authenticate_user,
    change_password,
    create_access_token,
    get_current_user,
    register_user,
)
from app.services.rate_limiter import rate_limit

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=60))],
)
async def register(payload: UserCreate, db: AsyncSession = Depends(get_db)):
    """Register a new user account."""
    return await register_user(db, email=payload.email, password=payload.password)


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def login(payload: UserCreate, db: AsyncSession = Depends(get_db)):
    """Authenticate user credentials and return a Bearer JWT token."""
    user = await authenticate_user(db, email=payload.email, password=payload.password)
    token = create_access_token(user.id, user.email)
    return TokenResponse(access_token=token)


@router.post("/change-password")
async def update_password(
    payload: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update the authenticated user's password."""
    await change_password(
        db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return {"detail": "Password updated successfully."}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete the authenticated user and all associated data."""
    await db.delete(current_user)
    await db.commit()
