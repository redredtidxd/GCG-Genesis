"""Tutorial progress with workspace-verified requirements.

Lesson content lives in the frontend. This module owns the accepted lesson ids,
which lessons may be completed, and the requirement check for practical lessons.
A lesson that depends on a workspace requirement can only be completed after the
real workspace state satisfies that requirement.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.dataset import Dataset, DatasetVersion
from app.models.google_drive import GoogleDriveConnection
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.tutorial import TutorialProgress
from app.schemas.tutorial import (
    TutorialProgressItem,
    TutorialProgressResponse,
    TutorialRequirementState,
)

# Available lessons mapped to the workspace requirement they verify, or None.
LESSON_REQUIREMENTS: dict[str, str | None] = {
    # Getting started
    "start-from-the-beginning": None,
    "what-is-gcg-genesis": None,
    "understanding-the-workspace": None,
    "creating-your-first-project": "project",
    "understanding-the-navigation": None,
    "account-and-workspace-settings": None,
    "system-setup-and-diagnostics": None,
    "help-center-and-troubleshooting": None,
    # Model development
    "what-is-a-model": None,
    "understanding-model-identifiers": None,
    "creating-a-model-in-model-studio": "model",
    "understanding-model-architectures": None,
    "creating-and-managing-model-versions": "model_version",
    "understanding-model-series": None,
    "model-tokenizer-links-and-readiness": "model_version",
    # Datasets
    "importing-datasets": "dataset_version",
    "understanding-dataset-samples": "dataset_version",
    "duplicates-and-malformed-records": "dataset_version",
    "train-validation-test-splits": "dataset_split",
    "tokenizers-and-token-counts": None,
    "training-a-tokenizer": "dataset_version",
    "dataset-pipeline-and-preparation": "dataset_version",
    # Training (M4–M5)
    "pretraining-from-scratch": None,
    "continued-pretraining": None,
    "supervised-fine-tuning": None,
    "training-configurations": None,
    "loss-validation-perplexity": None,
    "checkpoints-and-training-recovery": None,
    "understanding-gpu-requirements": None,
    # Compute (Genesis Compute Agent)
    "connect-your-computer-to-genesis": None,
    "worker-security-and-isolation": None,
    "remote-jobs-and-cancellation": None,
    "verified-agent-updates": None,
    "reconnecting-and-revoking-workers": None,
    "training-center-with-remote-workers": None,
    # Compute monitoring (GPU Watcher)
    "local-gpu": None,
    "google-colab": None,
    "remote-linux-servers": None,
    "gcg-compute-connector": None,
    "connection-states-and-permissions": None,
    # Security and integrations (M5)
    "security-roles-and-access": None,
    "http-https-production-security": None,
    "connecting-google-drive": None,
    "browsing-and-searching-google-drive": "google_drive",
    "importing-models-from-google-drive": "google_drive",
    "understanding-model-formats": None,
    "import-manager-and-source-imports": "project",
    "unexus-project-view": None,
    # Operations
    "scheduling-training-jobs": None,
    "gpu-watcher-and-compute-environments": None,
    "notifications-and-preferences": None,
    # Experiments and checkpoints (M5–M6)
    "creating-experiments": None,
    "comparing-training-runs": None,
    "latest-and-best-checkpoints": None,
    "recovering-interrupted-training": None,
    "evaluating-checkpoints-and-models": None,
}

# Every shipped tutorial lesson now describes a real, available feature.
# New planned lessons must be added here until the feature exists in the app.
PLANNED_LESSON_IDS: frozenset[str] = frozenset()

LESSON_IDS = frozenset(LESSON_REQUIREMENTS) | PLANNED_LESSON_IDS

REQUIREMENT_MESSAGES: dict[str, str] = {
    "project": "Create at least one project in the workspace first.",
    "model": "Register at least one model in Model Studio first.",
    "model_version": "Add at least one model version in Model Studio first.",
    "dataset": "Create at least one dataset in Dataset Manager first.",
    "dataset_version": "Import at least one dataset version in Dataset Manager first.",
    "dataset_split": "Create a train, validation, and test split for a dataset version first.",
    "google_drive": "Connect a Google Drive account in the Google Drive page first.",
}


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


def read_requirements(db: Session, owner_id: str) -> TutorialRequirementState:
    """Read requirement facts from real workspace rows. Nothing is estimated."""

    model_ids = select(RegisteredModel.id).where(RegisteredModel.owner_id == owner_id)
    dataset_ids = select(Dataset.id).where(Dataset.owner_id == owner_id)

    return TutorialRequirementState(
        project=_count(
            db,
            select(func.count(Project.id)).where(Project.owner_id == owner_id),
        )
        > 0,
        model=_count(
            db,
            select(func.count(RegisteredModel.id)).where(
                RegisteredModel.owner_id == owner_id
            ),
        )
        > 0,
        model_version=_count(
            db,
            select(func.count(ModelVersion.id)).where(ModelVersion.model_id.in_(model_ids)),
        )
        > 0,
        dataset=_count(
            db,
            select(func.count(Dataset.id)).where(Dataset.owner_id == owner_id),
        )
        > 0,
        dataset_version=_count(
            db,
            select(func.count(DatasetVersion.id)).where(
                DatasetVersion.dataset_id.in_(dataset_ids)
            ),
        )
        > 0,
        dataset_split=_count(
            db,
            select(func.count(DatasetVersion.id)).where(
                DatasetVersion.dataset_id.in_(dataset_ids),
                DatasetVersion.split_manifest.is_not(None),
            ),
        )
        > 0,
        google_drive=_count(
            db,
            select(func.count(GoogleDriveConnection.id)).where(
                GoogleDriveConnection.owner_id == owner_id
            ),
        )
        > 0,
    )


def get_progress(db: Session, owner_id: str) -> TutorialProgressResponse:
    rows = list(
        db.scalars(
            select(TutorialProgress)
            .where(TutorialProgress.owner_id == owner_id)
            .order_by(TutorialProgress.completed_at, TutorialProgress.lesson_id)
        )
    )
    return TutorialProgressResponse(
        items=[
            TutorialProgressItem(lesson_id=row.lesson_id, completed_at=row.completed_at)
            for row in rows
        ],
        requirements=read_requirements(db, owner_id),
    )


def set_lesson_completed(
    db: Session, owner_id: str, lesson_id: str, *, completed: bool
) -> TutorialProgressResponse:
    if lesson_id in PLANNED_LESSON_IDS:
        raise AppError(
            status_code=409,
            code="tutorial_lesson_planned",
            message="This lesson covers a planned feature and cannot be completed yet.",
        )
    if lesson_id not in LESSON_REQUIREMENTS:
        raise AppError(
            status_code=404,
            code="tutorial_lesson_not_found",
            message="Tutorial lesson not found.",
        )

    existing = db.scalar(
        select(TutorialProgress).where(
            TutorialProgress.owner_id == owner_id,
            TutorialProgress.lesson_id == lesson_id,
        )
    )

    if not completed:
        if existing is not None:
            db.delete(existing)
            db.commit()
        return get_progress(db, owner_id)

    requirement = LESSON_REQUIREMENTS[lesson_id]
    if requirement is not None:
        requirements = read_requirements(db, owner_id)
        if not getattr(requirements, requirement):
            message = REQUIREMENT_MESSAGES[requirement]
            raise AppError(
                status_code=409,
                code="tutorial_requirement_not_met",
                message=message,
                fields=[field_error("lesson_id", message)],
            )

    if existing is None:
        db.add(
            TutorialProgress(
                id=new_id(),
                owner_id=owner_id,
                lesson_id=lesson_id,
                completed_at=utcnow(),
            )
        )
        try:
            db.commit()
        except IntegrityError:
            # A concurrent request completed the same lesson. Keep one row.
            db.rollback()
    return get_progress(db, owner_id)
