"""Authentication and user session schemas."""

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import Role


class AuthenticatedUser(BaseModel):
    uid: str
    email: str
    display_name: str
    role: Role
    auth_provider: str = "demo"


class DemoLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4, max_length=128)
    persona: str = Field(
        default="student",
        description="Requested demo persona (only honored for matching seeded demo credentials).",
    )


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthenticatedUser
    app_env: str
