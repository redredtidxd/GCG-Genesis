"""Dataset tokenization records: real token counts per dataset version and tokenizer."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.dataset import Dataset, DatasetVersion
from app.models.job import Job
from app.models.tokenizer import DatasetTokenization, Tokenizer
from app.schemas.tokenizer import (
    DatasetTokenizationCreate,
    DatasetTokenizationListResponse,
    DatasetTokenizationResponse,
)
from app.services import audit_service


def _get_dataset_version(
    db: Session, owner_id: str, dataset_id: str, version_id: str
) -> tuple[Dataset, DatasetVersion]:
    row = db.execute(
        select(Dataset, DatasetVersion)
        .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.id)
        .where(
            Dataset.id == dataset_id,
            Dataset.owner_id == owner_id,
            DatasetVersion.id == version_id,
        )
    ).first()
    if row is None:
        # Distinguish a missing dataset from a missing version without leaking foreign rows.
        dataset = db.scalar(
            select(Dataset).where(Dataset.id == dataset_id, Dataset.owner_id == owner_id)
        )
        if dataset is None:
            raise AppError(status_code=404, code="dataset_not_found", message="Dataset not found.")
        raise AppError(
            status_code=404, code="dataset_version_not_found", message="Dataset version not found."
        )
    return row[0], row[1]


def _response(
    row: DatasetTokenization, tokenizer: Tokenizer, version: DatasetVersion
) -> DatasetTokenizationResponse:
    return DatasetTokenizationResponse(
        id=row.id,
        dataset_id=version.dataset_id,
        dataset_version_id=row.dataset_version_id,
        dataset_version=version.version,
        tokenizer_id=tokenizer.id,
        tokenizer_name=tokenizer.name,
        tokenizer_identifier=tokenizer.identifier,
        tokenizer_version=tokenizer.version,
        tokenizer_algorithm=tokenizer.algorithm,
        tokenizer_status=tokenizer.status,
        run_number=row.run_number,
        token_count=row.token_count,
        document_count=row.document_count,
        failed_document_count=row.failed_document_count,
        status=row.status,
        processing_config=dict(row.processing_config or {}),
        result_metadata=dict(row.result_metadata) if row.result_metadata else None,
        error_code=row.error_code,
        error_message=row.error_message,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _get_tokenization(
    db: Session, owner_id: str, tokenization_id: str
) -> tuple[DatasetTokenization, Tokenizer, DatasetVersion]:
    row = db.execute(
        select(DatasetTokenization, Tokenizer, DatasetVersion)
        .join(Tokenizer, Tokenizer.id == DatasetTokenization.tokenizer_id)
        .join(DatasetVersion, DatasetVersion.id == DatasetTokenization.dataset_version_id)
        .where(
            DatasetTokenization.id == tokenization_id,
            DatasetTokenization.owner_id == owner_id,
            Tokenizer.owner_id == owner_id,
        )
    ).first()
    if row is None:
        raise AppError(
            status_code=404, code="dataset_tokenization_not_found", message="Tokenization record not found."
        )
    return row[0], row[1], row[2]


def get_tokenization_response(
    db: Session, owner_id: str, tokenization_id: str
) -> DatasetTokenizationResponse:
    row, tokenizer, version = _get_tokenization(db, owner_id, tokenization_id)
    return _response(row, tokenizer, version)


def list_tokenizations(
    db: Session, owner_id: str, dataset_id: str, version_id: str
) -> DatasetTokenizationListResponse:
    _get_dataset_version(db, owner_id, dataset_id, version_id)
    rows = db.execute(
        select(DatasetTokenization, Tokenizer, DatasetVersion)
        .join(Tokenizer, Tokenizer.id == DatasetTokenization.tokenizer_id)
        .join(DatasetVersion, DatasetVersion.id == DatasetTokenization.dataset_version_id)
        .where(
            DatasetTokenization.dataset_version_id == version_id,
            DatasetTokenization.owner_id == owner_id,
            Tokenizer.owner_id == owner_id,
        )
        .order_by(DatasetTokenization.created_at.desc(), DatasetTokenization.id.desc())
    ).all()
    items = [_response(row, tokenizer, version) for row, tokenizer, version in rows]
    return DatasetTokenizationListResponse(items=items, total=len(items))


def create_tokenization(
    db: Session,
    owner_id: str,
    actor_id: str,
    dataset_id: str,
    version_id: str,
    payload: DatasetTokenizationCreate,
) -> tuple[DatasetTokenizationResponse, str]:
    dataset, version = _get_dataset_version(db, owner_id, dataset_id, version_id)
    if dataset.status == "archived":
        raise AppError(
            status_code=409,
            code="dataset_archived",
            message="This dataset is archived. Restore it before tokenizing a version.",
        )
    tokenizer = db.scalar(
        select(Tokenizer).where(
            Tokenizer.id == payload.tokenizer_id, Tokenizer.owner_id == owner_id
        )
    )
    if tokenizer is None:
        raise AppError(status_code=404, code="tokenizer_not_found", message="Tokenizer not found.")
    if tokenizer.project_id != dataset.project_id:
        message = "The tokenizer version belongs to a different project than the dataset."
        raise AppError(
            status_code=422,
            code="tokenizer_project_mismatch",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    if tokenizer.status != "ready":
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="The tokenizer version is not ready. Choose a ready tokenizer version.",
        )

    existing_runs = int(
        db.scalar(
            select(func.count(DatasetTokenization.id)).where(
                DatasetTokenization.dataset_version_id == version.id,
                DatasetTokenization.tokenizer_id == tokenizer.id,
            )
        )
        or 0
    )
    if existing_runs > 0 and not payload.force_rerun:
        raise AppError(
            status_code=409,
            code="dataset_tokenization_exists",
            message=(
                "This dataset version has already been tokenized with this tokenizer version. "
                "Set force_rerun=true to request a new processing run."
            ),
            fields=[
                field_error(
                    "tokenizer_id",
                    "A tokenization record already exists for this dataset version and tokenizer version.",
                )
            ],
        )
    run_number = existing_runs + 1
    now = utcnow()
    tokenization_id = new_id()
    job_id = new_id()
    job = Job(
        id=job_id,
        owner_id=owner_id,
        project_id=dataset.project_id,
        kind="dataset.tokenize",
        title=f"Tokenize {dataset.identifier} {version.version} with {tokenizer.identifier} {tokenizer.version}"[:160],
        state="queued",
        params={
            "tokenization_id": tokenization_id,
            "dataset_version_id": version.id,
            "tokenizer_id": tokenizer.id,
        },
        created_at=now,
    )
    row = DatasetTokenization(
        id=tokenization_id,
        owner_id=owner_id,
        dataset_version_id=version.id,
        tokenizer_id=tokenizer.id,
        run_number=run_number,
        status="queued",
        processing_config={
            "include_duplicates": payload.include_duplicates,
            "add_special_tokens": False,
        },
        created_at=now,
    )
    db.add(row)
    db.add(job)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="dataset.tokenization_queued",
        resource_type="dataset_version",
        resource_id=version.id,
        summary=(
            f"Queued real token counting run {run_number} for {dataset.name} {version.version} "
            f"with tokenizer {tokenizer.name} {tokenizer.version}."
        ),
        details={
            "tokenization_id": tokenization_id,
            "dataset_id": dataset.id,
            "tokenizer_id": tokenizer.id,
            "run_number": run_number,
            "include_duplicates": payload.include_duplicates,
            "job_id": job_id,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            status_code=409,
            code="dataset_tokenization_exists",
            message="A concurrent tokenization run already exists. Refresh and try again.",
        ) from None
    db.refresh(row)
    return _response(row, tokenizer, version), job_id
