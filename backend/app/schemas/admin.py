from typing import Literal

from pydantic import BaseModel

from app.schemas.auth import UserResponse
from app.schemas.common import UtcDatetime


class AdminUserResponse(UserResponse):
    last_login_at: UtcDatetime | None = None


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int


class UserRoleUpdateRequest(BaseModel):
    role: Literal["user", "member", "admin"]
