"""Durable CheckpointManager: atomic save, verification, pinning, deletion."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import new_id, utcnow
from app.engine.checkpointing.manifest import (
    MANIFEST_FILE,
    MODEL_FILE,
    STATE_FILE,
    CheckpointFileInfo,
    CheckpointManifest,
)
from app.engine.checkpointing.registry import (
    CHECKPOINT_CONTRACT_VERSION,
    CHECKPOINT_FORMAT_VERSION,
    CHECKPOINT_MEDIA_TYPE,
    CheckpointRegistry,
)
from app.engine.checkpointing.retention import (
    RetentionManager,
    active_resume_checkpoint_ids,
)
from app.engine.checkpointing.serializer import (
    CheckpointSerializationError,
    CheckpointSerializer,
)
from app.engine.checkpointing.storage import CheckpointStorage, CheckpointStorageError
from app.engine.checkpointing.validator import CheckpointValidator
from app.engine.training.checkpoint import TrainingState
from app.engine.training.errors import TrainingEngineError
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.services import artifact_service, audit_service


@dataclass(frozen=True)
class CheckpointJobContext:
    owner_id: str
    project_id: str
    training_job_id: str
    model_id: str
    model_version_id: str
    strategy: str
    precision: str
    device: str
    config_hash: str
    model_config: dict[str, Any]
    training_config: dict[str, Any]
    model_snapshot: dict[str, Any]
    dataset_snapshot: dict[str, Any]
    strategy_snapshot: dict[str, Any]
    dataset_version_id: str
    pipeline_run_id: str
    dataset_artifact_id: str
    dataset_artifact_sha256: str
    tokenizer_id: str
    tokenizer_version: str
    tokenizer_algorithm: str
    tokenizer_vocab_size: int
    tokenizer_artifact_sha256: str


class CheckpointManager:
    """Coordinates staging, validation, artifact storage, metadata, and retention."""

    def __init__(self) -> None:
        settings = get_settings()
        self.storage = CheckpointStorage(settings.artifact_root)
        self.validator = CheckpointValidator(self.storage)
        self.serializer = CheckpointSerializer()

    @staticmethod
    def _error(code: str, message: str) -> TrainingEngineError:
        return TrainingEngineError(code, message)

    def _build_manifest(
        self,
        *,
        checkpoint_id: str,
        context: CheckpointJobContext,
        state: TrainingState,
        step: int,
        epoch: int,
        trigger: str,
        checkpoint_type: str,
        files: dict[str, CheckpointFileInfo],
        created_at: datetime,
    ) -> CheckpointManifest:
        progress = dict(state.progress or {})
        metrics = list(progress.get("metrics") or [])
        if checkpoint_type == "full":
            manifest_progress = {key: value for key, value in progress.items() if key != "metrics"}
            manifest_metrics = metrics
        else:
            # Weights-only metadata is informational. It never claims progress
            # or training-state restoration.
            manifest_progress = {
                key: progress.get(key)
                for key in (
                    "step",
                    "epoch",
                    "tokens_processed",
                    "train_loss",
                    "validation_loss",
                )
            }
            manifest_progress["restore_supported"] = False
            manifest_metrics = []
        rng_state = state.rng_state if isinstance(state.rng_state, dict) else {}
        return CheckpointManifest(
            checkpoint_id=checkpoint_id,
            owner_id=context.owner_id,
            project_id=context.project_id,
            training_job_id=context.training_job_id,
            model_id=context.model_id,
            model_version_id=context.model_version_id,
            checkpoint_type=checkpoint_type,
            trigger=trigger,
            resumable=CheckpointRegistry.resumable(checkpoint_type),
            step=step,
            epoch=epoch,
            tokens_processed=state.tokens_processed,
            created_at=created_at,
            train_loss=progress.get("train_loss"),
            validation_loss=progress.get("validation_loss"),
            best_validation_loss=progress.get("best_validation_loss"),
            config_hash=context.config_hash,
            strategy=context.strategy,
            precision=context.precision,
            device=context.device,
            architecture=str(context.model_config.get("architecture", "decoder_only_transformer")),
            architecture_config=dict(context.model_config),
            training_config=dict(context.training_config),
            model_snapshot=dict(context.model_snapshot),
            dataset_snapshot=dict(context.dataset_snapshot),
            strategy_snapshot=dict(context.strategy_snapshot),
            dataset_version_id=context.dataset_version_id,
            pipeline_run_id=context.pipeline_run_id,
            dataset_artifact_id=context.dataset_artifact_id,
            dataset_artifact_sha256=context.dataset_artifact_sha256,
            tokenizer_id=context.tokenizer_id,
            tokenizer_version=context.tokenizer_version,
            tokenizer_algorithm=context.tokenizer_algorithm,
            tokenizer_vocab_size=context.tokenizer_vocab_size,
            tokenizer_artifact_sha256=context.tokenizer_artifact_sha256,
            progress=manifest_progress,
            metrics=manifest_metrics,
            rng_components={key: value is not None for key, value in rng_state.items()},
            files=files,
        )

    @staticmethod
    def _state_payload(state: TrainingState) -> dict[str, Any]:
        return {
            "contract_version": state.contract_version,
            "job_id": state.job_id,
            "config_hash": state.config_hash,
            "step": state.step,
            "epoch": state.epoch,
            "tokens_processed": state.tokens_processed,
            "optimizer_state": state.optimizer_state,
            "scheduler_state": state.scheduler_state,
            "scaler_state": state.scaler_state,
            "rng_state": state.rng_state,
            "progress": state.progress,
            "metadata": state.metadata,
        }

    def save_checkpoint(
        self,
        db: Session,
        *,
        context: CheckpointJobContext,
        state: TrainingState,
        trigger: str,
        checkpoint_type: str,
    ) -> Checkpoint:
        if not CheckpointRegistry.is_type(checkpoint_type):
            raise self._error("checkpoint_type_invalid", "Checkpoint type must be full or weights_only.")
        if not CheckpointRegistry.is_trigger(trigger):
            raise self._error("checkpoint_trigger_invalid", "Checkpoint trigger is not supported.")
        if not isinstance(state, TrainingState):
            raise self._error("checkpoint_state_invalid", "Checkpoint state is not a TrainingState.")
        if state.contract_version != CHECKPOINT_CONTRACT_VERSION:
            raise self._error("checkpoint_state_invalid", "Checkpoint training-state contract version is invalid.")
        if state.job_id != context.training_job_id:
            raise self._error("checkpoint_state_invalid", "Checkpoint state belongs to a different training job.")
        if state.config_hash != context.config_hash:
            raise self._error("checkpoint_state_invalid", "Checkpoint state configuration hash does not match the job.")
        progress = state.progress if isinstance(state.progress, dict) else {}
        if int(progress.get("step", state.step)) != int(state.step):
            raise self._error("checkpoint_state_invalid", "Checkpoint step is inconsistent with its progress.")
        if int(progress.get("epoch", state.epoch)) != int(state.epoch):
            raise self._error("checkpoint_state_invalid", "Checkpoint epoch is inconsistent with its progress.")
        accumulation = progress.get("gradient_accumulation") or {}
        if checkpoint_type == "full":
            if accumulation.get("safe_boundary") is not True or int(accumulation.get("micro_steps_done", 1)) != 0:
                raise self._error(
                    "checkpoint_unsafe_boundary",
                    "Checkpoints can only be saved at safe optimizer-step boundaries with no partial accumulation.",
                )
            if not isinstance(progress.get("dataset_cursor"), dict):
                raise self._error("checkpoint_state_invalid", "Checkpoint is missing its dataset cursor state.")

        existing = db.scalar(
            select(Checkpoint.id).where(
                Checkpoint.training_job_id == context.training_job_id,
                Checkpoint.step == state.step,
                Checkpoint.checkpoint_type == checkpoint_type,
                Checkpoint.trigger == trigger,
            )
        )
        if existing is not None:
            raise self._error(
                "checkpoint_already_exists",
                "A checkpoint with this job, step, type, and trigger already exists; it is never overwritten.",
            )

        checkpoint_id = new_id()
        now = utcnow()
        staging = self.storage.staging_dir(checkpoint_id)
        artifact_sha: str | None = None
        artifact_id: str | None = None
        committed = False
        try:
            state_payload = (
                self._state_payload(state) if checkpoint_type == "full" else None
            )
            files = self.serializer.serialize_bundle(
                staging,
                model_state=dict(state.model_state or {}),
                state_payload=state_payload,
            )
            if checkpoint_type == "full" and STATE_FILE not in files:
                raise self._error("checkpoint_state_invalid", "Full checkpoint did not serialize training state.")
            if checkpoint_type == "weights_only" and STATE_FILE in files:
                raise self._error("checkpoint_state_invalid", "Weights-only checkpoint must not serialize training state.")
            manifest = self._build_manifest(
                checkpoint_id=checkpoint_id,
                context=context,
                state=state,
                step=state.step,
                epoch=state.epoch,
                trigger=trigger,
                checkpoint_type=checkpoint_type,
                files=files,
                created_at=now,
            )
            manifest_bytes = manifest.canonical_json().encode("utf-8")
            self.storage.write_atomic_bytes(staging / MANIFEST_FILE, manifest_bytes)
            manifest_hash = CheckpointStorage.file_sha256(staging / MANIFEST_FILE)

            serialization_errors = self.serializer.verify_directory(staging, files)
            if serialization_errors:
                raise self._error("checkpoint_serialization_verification_failed", " ".join(serialization_errors))
            bundle_path = staging / "checkpoint.gckpt"
            archive_sha, archive_size = self.storage.package_directory(staging, bundle_path)
            verification = self.validator.verify_bundle(
                bundle_path,
                expected_sha256=archive_sha,
                expected_size_bytes=archive_size,
                expected_manifest_hash=manifest_hash,
                expected_fields={
                    "checkpoint_id": checkpoint_id,
                    "training_job_id": context.training_job_id,
                    "checkpoint_type": checkpoint_type,
                    "trigger": trigger,
                    "step": state.step,
                    "epoch": state.epoch,
                    "resumable": CheckpointRegistry.resumable(checkpoint_type),
                },
            )
            if not verification.ok:
                raise self._error(
                    "checkpoint_verification_failed",
                    "New checkpoint failed verification: " + "; ".join(verification.errors),
                )

            filename = (
                f"checkpoint-{context.training_job_id[:8]}-step-{state.step}-"
                f"{checkpoint_type}-{checkpoint_id[:8]}.gckpt"
            )
            try:
                artifact = artifact_service.store_file(
                    db,
                    context.owner_id,
                    bundle_path,
                    kind="checkpoint",
                    filename=filename,
                    media_type=CHECKPOINT_MEDIA_TYPE,
                )
            except AppError as exc:
                raise self._error(exc.code, exc.message) from None
            artifact_id = artifact.id
            artifact_sha = artifact.sha256

            is_latest = checkpoint_type == "full"
            is_best = bool(checkpoint_type == "full" and trigger == "best")
            if is_latest:
                db.execute(
                    update(Checkpoint)
                    .where(
                        Checkpoint.training_job_id == context.training_job_id,
                        Checkpoint.is_latest.is_(True),
                        Checkpoint.checkpoint_type == "full",
                    )
                    .values(is_latest=False, updated_at=now)
                )
            weights_info = files[MODEL_FILE]
            state_info = files.get(STATE_FILE)
            row = Checkpoint(
                id=checkpoint_id,
                owner_id=context.owner_id,
                project_id=context.project_id,
                training_job_id=context.training_job_id,
                model_id=context.model_id,
                model_version_id=context.model_version_id,
                artifact_id=artifact.id,
                checkpoint_type=checkpoint_type,
                trigger=trigger,
                is_latest=is_latest,
                is_best=is_best,
                pinned=False,
                pinned_at=None,
                step=state.step,
                epoch=state.epoch,
                tokens_processed=state.tokens_processed,
                train_loss=manifest.train_loss,
                validation_loss=manifest.validation_loss,
                best_validation_loss=manifest.best_validation_loss,
                config_hash=context.config_hash,
                strategy=context.strategy,
                precision=context.precision,
                device=context.device,
                resumable=CheckpointRegistry.resumable(checkpoint_type),
                format_version=CHECKPOINT_FORMAT_VERSION,
                contract_version=CHECKPOINT_CONTRACT_VERSION,
                manifest_hash=manifest_hash,
                manifest=manifest.model_dump(mode="json"),
                artifact_sha256=archive_sha,
                artifact_size_bytes=archive_size,
                weights_sha256=weights_info.sha256,
                weights_size_bytes=weights_info.size_bytes,
                state_sha256=state_info.sha256 if state_info else None,
                state_size_bytes=state_info.size_bytes if state_info else None,
                verification_status="verified",
                last_verified_at=now,
                verification_error=None,
                created_at=now,
                updated_at=now,
            )
            db.add(row)
            audit_service.record(
                db,
                owner_id=context.owner_id,
                actor_id=context.owner_id,
                action="checkpoint.best" if is_best else "checkpoint.created",
                resource_type="checkpoint",
                resource_id=checkpoint_id,
                summary=(
                    f"Saved {checkpoint_type} checkpoint for training job {context.training_job_id} "
                    f"at step {state.step} ({trigger} trigger, {archive_size:,} bytes)."
                ),
                details={
                    "checkpoint_id": checkpoint_id,
                    "training_job_id": context.training_job_id,
                    "checkpoint_type": checkpoint_type,
                    "trigger": trigger,
                    "step": state.step,
                    "epoch": state.epoch,
                    "validation_loss": manifest.validation_loss,
                    "best_validation_loss": manifest.best_validation_loss,
                    "artifact_sha256": archive_sha,
                    "artifact_size_bytes": archive_size,
                    "manifest_hash": manifest_hash,
                    "resumable": row.resumable,
                },
            )
            db.commit()
            committed = True
            row_id = row.id
            RetentionManager().enforce(db, context.owner_id, context.training_job_id)
            db.expire_all()
            saved = db.get(Checkpoint, row_id)
            if saved is None:
                raise self._error("checkpoint_retention_error", "Saved checkpoint unexpectedly disappeared during retention.")
            return saved
        except IntegrityError:
            db.rollback()
            raise self._error(
                "checkpoint_conflict",
                "A checkpoint with this job, step, type, and trigger was created concurrently; existing checkpoints are never overwritten.",
            ) from None
        except (CheckpointSerializationError, CheckpointStorageError) as exc:
            db.rollback()
            raise self._error(exc.code, exc.message) from None
        except TrainingEngineError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise
        finally:
            self.storage.remove_staging(checkpoint_id)
            if artifact_sha and not committed:
                # The database row was not committed. Remove an orphaned bundle
                # only if no artifact metadata row references the same content.
                try:
                    remaining = db.scalar(
                        select(func.count(Artifact.id)).where(
                            Artifact.owner_id == context.owner_id,
                            Artifact.sha256 == artifact_sha,
                        )
                    )
                    if not remaining:
                        artifact_service.get_store().remove(
                            artifact_service.get_store().storage_key(artifact_sha)
                        )
                except Exception:
                    pass

    def verify_checkpoint(self, db: Session, checkpoint: Checkpoint) -> tuple[bool, list[str]]:
        now = utcnow()
        errors: list[str] = []
        artifact = db.scalar(
            select(Artifact).where(
                Artifact.id == checkpoint.artifact_id,
                Artifact.owner_id == checkpoint.owner_id,
            )
        )
        if artifact is None:
            errors = ["Checkpoint artifact metadata is missing."]
        else:
            try:
                store = artifact_service.get_store()
                path = store.path_for(artifact.storage_key)
            except Exception:
                path = None
            if path is None:
                errors = ["Checkpoint artifact storage key is invalid."]
            else:
                result = self.validator.verify_bundle(
                    path,
                    expected_sha256=artifact.sha256,
                    expected_size_bytes=artifact.size_bytes,
                    expected_manifest_hash=checkpoint.manifest_hash,
                    expected_fields={
                        "checkpoint_id": checkpoint.id,
                        "training_job_id": checkpoint.training_job_id,
                        "checkpoint_type": checkpoint.checkpoint_type,
                        "trigger": checkpoint.trigger,
                        "step": checkpoint.step,
                        "epoch": checkpoint.epoch,
                        "config_hash": checkpoint.config_hash,
                        "resumable": checkpoint.resumable,
                    },
                )
                errors = result.errors
                if result.ok and (artifact.sha256 != checkpoint.artifact_sha256 or artifact.size_bytes != checkpoint.artifact_size_bytes):
                    errors = ["Checkpoint artifact metadata changed after the checkpoint was recorded."]
        ok = not errors
        checkpoint.verification_status = "verified" if ok else "failed"
        checkpoint.last_verified_at = now
        checkpoint.verification_error = None if ok else "; ".join(errors)[:300]
        checkpoint.updated_at = now
        audit_service.record(
            db,
            owner_id=checkpoint.owner_id,
            actor_id=checkpoint.owner_id,
            action="checkpoint.verified" if ok else "checkpoint.verification_failed",
            resource_type="checkpoint",
            resource_id=checkpoint.id,
            summary=(
                f"Verified checkpoint {checkpoint.id} at step {checkpoint.step}."
                if ok
                else f"Checkpoint {checkpoint.id} failed integrity verification."
            ),
            details={
                "checkpoint_id": checkpoint.id,
                "training_job_id": checkpoint.training_job_id,
                "step": checkpoint.step,
                "verification_status": checkpoint.verification_status,
                "errors": errors,
            },
        )
        db.commit()
        db.refresh(checkpoint)
        return ok, errors

    def set_pinned(
        self, db: Session, checkpoint: Checkpoint, *, pinned: bool, actor_id: str
    ) -> Checkpoint:
        now = utcnow()
        changed = checkpoint.pinned != pinned
        checkpoint.pinned = pinned
        checkpoint.pinned_at = now if pinned else None
        checkpoint.updated_at = now
        if changed:
            audit_service.record(
                db,
                owner_id=checkpoint.owner_id,
                actor_id=actor_id,
                action="checkpoint.pinned" if pinned else "checkpoint.unpinned",
                resource_type="checkpoint",
                resource_id=checkpoint.id,
                summary=(
                    f"Pinned checkpoint {checkpoint.id} at step {checkpoint.step}."
                    if pinned
                    else f"Unpinned checkpoint {checkpoint.id} at step {checkpoint.step}."
                ),
                details={
                    "checkpoint_id": checkpoint.id,
                    "training_job_id": checkpoint.training_job_id,
                    "pinned": pinned,
                },
            )
            db.commit()
            db.refresh(checkpoint)
        return checkpoint

    def delete_checkpoint(
        self, db: Session, checkpoint: Checkpoint, *, actor_id: str
    ) -> None:
        if checkpoint.pinned:
            raise self._error(
                "checkpoint_pinned",
                "This checkpoint is pinned. Unpin it before deleting it.",
            )
        in_use = active_resume_checkpoint_ids(db, checkpoint.owner_id)
        if checkpoint.id in in_use:
            raise self._error(
                "checkpoint_in_use",
                "This checkpoint is used by an active resumed training job and cannot be deleted.",
            )
        checkpoint_id = checkpoint.id
        training_job_id = checkpoint.training_job_id
        step = checkpoint.step
        was_latest = bool(checkpoint.is_latest and checkpoint.checkpoint_type == "full")
        artifact_id = checkpoint.artifact_id
        db.delete(checkpoint)
        db.flush()
        if was_latest:
            replacement = db.scalar(
                select(Checkpoint)
                .where(
                    Checkpoint.training_job_id == training_job_id,
                    Checkpoint.checkpoint_type == "full",
                    Checkpoint.id != checkpoint_id,
                )
                .order_by(Checkpoint.step.desc(), Checkpoint.created_at.desc())
                .limit(1)
            )
            if replacement is not None:
                replacement.is_latest = True
                replacement.updated_at = utcnow()
        audit_service.record(
            db,
            owner_id=checkpoint.owner_id,
            actor_id=actor_id,
            action="checkpoint.deleted",
            resource_type="checkpoint",
            resource_id=checkpoint_id,
            summary=f"Deleted checkpoint {checkpoint_id} at step {step}.",
            details={
                "checkpoint_id": checkpoint_id,
                "training_job_id": training_job_id,
                "step": step,
            },
        )
        owner_id = checkpoint.owner_id
        db.commit()
        artifact_service.cleanup_unreferenced(db, owner_id, [artifact_id])
