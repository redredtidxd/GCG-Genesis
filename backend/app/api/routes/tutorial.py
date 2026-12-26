from fastapi import APIRouter, Path

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.tutorial import TutorialLessonProgressUpdate, TutorialProgressResponse
from app.services import tutorial_service

router = APIRouter(prefix="/tutorial", tags=["Tutorial"])


@router.get(
    "/progress",
    response_model=TutorialProgressResponse,
    summary="Read tutorial progress and workspace requirement state",
)
def read_tutorial_progress(auth: CurrentAuth, db: DbSession) -> TutorialProgressResponse:
    return tutorial_service.get_progress(db, auth.user.id)


@router.put(
    "/progress/{lesson_id}",
    response_model=TutorialProgressResponse,
    summary="Mark an available tutorial lesson complete or incomplete",
    responses={
        404: {"description": "Unknown lesson id."},
        409: {"description": "The lesson is planned or its workspace requirement is not met."},
    },
)
def update_tutorial_progress(
    lesson_id: str = Path(min_length=1, max_length=64),
    *,
    payload: TutorialLessonProgressUpdate,
    auth: CsrfAuth,
    db: DbSession,
) -> TutorialProgressResponse:
    return tutorial_service.set_lesson_completed(
        db, auth.user.id, lesson_id, completed=payload.completed
    )
