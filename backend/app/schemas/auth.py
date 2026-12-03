from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


class AntiSpam(BaseModel):
    # Honeypot: hidden from people, filled in by naive bots. Must stay empty.
    website: str = Field(default="", max_length=200)
    captcha_token: str | None = Field(default=None, max_length=4096)


PASSWORD_MIN, PASSWORD_MAX = 10, 256


def check_password(v: str) -> str:
    """Single password policy for sign-up, reset and change. Mirrored in the frontend."""
    if len(v) < PASSWORD_MIN or len(v) > PASSWORD_MAX:
        raise ValueError(f"Use {PASSWORD_MIN} to {PASSWORD_MAX} characters")
    if v.isdigit() or v.isalpha():
        raise ValueError("Mix letters with numbers or symbols")
    if len(set(v)) < 5:
        raise ValueError("Use at least 5 different characters")
    if v != v.strip():
        raise ValueError("Remove spaces at the start or end")
    return v


class RegisterIn(AntiSpam):
    email: EmailStr
    password: str = Field(max_length=PASSWORD_MAX)
    name: str = Field(default="", max_length=120)

    _pw = field_validator("password")(classmethod(lambda cls, v: check_password(v)))


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class OtpIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class EmailIn(AntiSpam):
    email: EmailStr


class ResetPasswordIn(TokenIn):
    password: str = Field(max_length=PASSWORD_MAX)

    _pw = field_validator("password")(classmethod(lambda cls, v: check_password(v)))


class ChangePasswordIn(BaseModel):
    # Empty only for accounts that have no password yet (signed up with Google/GitHub).
    current_password: str = Field(default="", max_length=PASSWORD_MAX)
    new_password: str = Field(max_length=PASSWORD_MAX)

    _pw = field_validator("new_password")(classmethod(lambda cls, v: check_password(v)))


class OrgOut(BaseModel):
    id: str
    name: str
    slug: str
    role: str
    is_personal: bool


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    email_verified: bool
    is_admin: bool
    has_password: bool = True  # False for accounts created with Google/GitHub that never set one
    created_at: datetime


class MeOut(BaseModel):
    user: UserOut
    organizations: list[OrgOut]


class SessionOut(BaseModel):
    authenticated: bool
    me: MeOut | None = None
