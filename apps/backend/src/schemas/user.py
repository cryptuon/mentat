"""User-related Pydantic schemas for API validation."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    """Schema for creating a new user account."""

    wallet_address: str = Field(..., min_length=32, max_length=44)
    email: EmailStr | None = None
    password: str | None = Field(None, min_length=8)
    username: str | None = Field(None, min_length=3, max_length=50)
    display_name: str | None = Field(None, max_length=100)
    nonce: str | None = None
    signature: str | None = None


class UserLogin(BaseModel):
    """Schema for user login (email/password or wallet)."""

    email: EmailStr | None = None
    password: str | None = None
    wallet_address: str | None = None
    nonce: str | None = None
    signature: str | None = None  # For wallet-based auth


class WalletChallengeRequest(BaseModel):
    """Schema for requesting a wallet sign-in challenge."""

    wallet_address: str = Field(..., min_length=32, max_length=44)


class WalletChallengeResponse(BaseModel):
    """Short-lived challenge message for wallet authentication."""

    wallet_address: str
    nonce: str
    domain: str
    message: str
    issued_at: datetime
    expires_at: datetime


class UserUpdate(BaseModel):
    """Schema for updating user profile."""

    username: str | None = Field(None, min_length=3, max_length=50)
    display_name: str | None = Field(None, max_length=100)
    avatar_url: str | None = Field(None, max_length=500)
    bio: str | None = None


class UserProfile(BaseModel):
    """Public user profile response."""

    id: UUID
    wallet_address: str
    username: str | None
    display_name: str | None
    avatar_url: str | None
    bio: str | None
    total_markets_created: int
    total_volume_generated: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserResponse(BaseModel):
    """Full user response (includes private fields for authenticated user)."""

    id: UUID
    wallet_address: str
    email: str | None
    username: str | None
    display_name: str | None
    avatar_url: str | None
    bio: str | None
    is_active: bool
    is_curator: bool
    is_admin: bool
    total_markets_created: int
    total_volume_generated: float
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    """JWT token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
