from pydantic import BaseModel, StrictBool

from app.schemas.common import UtcDatetime


class TutorialLessonProgressUpdate(BaseModel):
    completed: StrictBool


class TutorialProgressItem(BaseModel):
    lesson_id: str
    completed_at: UtcDatetime


class TutorialRequirementState(BaseModel):
    project: bool
    model: bool
    model_version: bool
    dataset: bool
    dataset_version: bool
    dataset_split: bool
    google_drive: bool = False


class TutorialProgressResponse(BaseModel):
    items: list[TutorialProgressItem]
    requirements: TutorialRequirementState
