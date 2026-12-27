from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import normalize_email
from app.schemas.common import UtcDatetime


def clean_display_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Name cannot contain control characters.")
    return cleaned


class SetupRequest(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_display_name(value)

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, value: object) -> str:
        return normalize_email(value)


class RegisterRequest(SetupRequest):
    pass


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, value: object) -> str:
        return normalize_email(value)


class ProfileUpdateRequest(BaseModel):
    name: str

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_display_name(value)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, value: object) -> str:
        return normalize_email(value)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=12, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)


class ResendVerificationRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, value: object) -> str:
        return normalize_email(value)


class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: bool = False


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    role: str
    email_verified: bool = False
    created_at: UtcDatetime


class AuthResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    force_credential_change: bool = False


class AuthStateResponse(BaseModel):
    setup_required: bool
    authenticated: bool
    user: UserResponse | None = None
    csrf_token: str | None = None
    registration_enabled: bool = True
    email_verification_required: bool = False


class RegisterResponse(BaseModel):
    verification_required: bool = False
    message: str
    email: str
    user: UserResponse | None = None
    csrf_token: str | None = None
    dev_verification_token: str | None = None


class PasswordResetResponse(BaseModel):
    message: str
    dev_token: str | None = None


class SessionResponse(BaseModel):
    id: str
    created_at: UtcDatetime
    expires_at: UtcDatetime
    last_seen_at: UtcDatetime | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    current: bool = False


class SessionListResponse(BaseModel):
    sessions: list[SessionResponse]
