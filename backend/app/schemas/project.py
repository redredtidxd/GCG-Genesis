import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.schemas.common import UtcDatetime

ProjectObjective = Literal["pretraining", "fine_tuning", "continued_pretraining", "experimental"]
ProjectStatus = Literal["active", "archived"]

_IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
DESCRIPTION_MAX_LENGTH = 2000
OBJECTIVE_VALUES: tuple[str, ...] = (
    "pretraining",
    "fine_tuning",
    "continued_pretraining",
    "experimental",
)


def clean_project_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Project name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Project name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Project name cannot contain control characters.")
    return cleaned


def clean_identifier(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Identifier is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 40:
        raise ValueError("Identifier must be 2 to 40 characters.")
    if not _IDENTIFIER_RE.fullmatch(cleaned):
        raise ValueError(
            "Use lowercase letters, numbers, and single hyphens. Start with a letter and end with a letter or number."
        )
    return cleaned


def clean_description(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("Description must be text.")
    cleaned = value.strip()
    if len(cleaned) > DESCRIPTION_MAX_LENGTH:
        raise ValueError(f"Description must be {DESCRIPTION_MAX_LENGTH} characters or fewer.")
    return cleaned


def _clean_optional_name(value: object) -> object:
    return None if value is None else clean_project_name(value)


def _clean_optional_description(value: object) -> object:
    return None if value is None else clean_description(value)


class ProjectCreate(BaseModel):
    name: str
    identifier: str
    description: str = ""
    objective: ProjectObjective = "pretraining"

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_project_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> str:
        return clean_description(value)


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    objective: ProjectObjective | None = None
    status: ProjectStatus | None = None

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> object:
        return _clean_optional_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> object:
        return _clean_optional_description(value)

    @model_validator(mode="after")
    def require_a_change(self) -> "ProjectUpdate":
        supplied = self.model_dump(exclude_unset=True, exclude_none=True)
        if not supplied:
            raise ValueError("Provide at least one field to update.")
        return self


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    identifier: str
    description: str
    objective: ProjectObjective
    status: ProjectStatus
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
    limit: int
    offset: int
