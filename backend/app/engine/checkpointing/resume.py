"""ResumeManager: validate compatibility, load bundles, create resumed jobs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import utcnow
from app.engine.checkpointing.manifest import (
    MODEL_FILE,
    STATE_FILE,
    STATE_TENSORS_FILE,
)
from app.engine.checkpointing.registry import CHECKPOINT_CONTRACT_VERSION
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
from app.models.model import ModelVersion, RegisteredModel
from app.models.tokenizer import Tokenizer
from app.models.training import TrainingJob
from app.schemas.checkpoint import CheckpointResumeRequest
from app.schemas.model import ModelConfig
from app.services import artifact_service, audit_service


@dataclass
class LoadedCheckpoint:
    manifest: dict[str, Any]
    model_state: dict[str, Any]
    training_state: TrainingState | None
    checkpoint_type: str


class ResumeManager:
    def __init__(self) -> None:
        from app.engine.checkpointing.manager import CheckpointManager

        self.manager = CheckpointManager()
        self.serializer = CheckpointSerializer()

    def _owned_checkpoint(self, db: Session, owner_id: str, checkpoint: Checkpoint) -> Checkpoint:
        if checkpoint.owner_id != owner_id:
            raise TrainingEngineError("checkpoint_not_found", "Checkpoint not found.")
        job = db.scalar(
            select(TrainingJob).where(
                TrainingJob.id == checkpoint.training_job_id,
                TrainingJob.owner_id == owner_id,
            )
        )
        if job is None:
            raise TrainingEngineError("checkpoint_not_found", "Checkpoint not found.")
        return checkpoint

    def _target_context(
        self,
        db: Session,
        owner_id: str,
        checkpoint: Checkpoint,
        *,
        target_model_version_id: str | None = None,
    ) -> dict[str, Any]:
        source_job = db.scalar(
            select(TrainingJob).where(
                TrainingJob.id == checkpoint.training_job_id,
                TrainingJob.owner_id == owner_id,
            )
        )
        if source_job is None:
            raise TrainingEngineError("checkpoint_source_missing", "The source training job is missing.")
        version_id = target_model_version_id or source_job.model_version_id
        version = db.get(ModelVersion, version_id)
        model = db.get(RegisteredModel, version.model_id) if version is not None else None
        if version is None or model is None or model.owner_id != owner_id:
            raise TrainingEngineError(
                "checkpoint_target_model_missing",
                "The target model version does not exist in this workspace.",
            )
        if model.project_id != source_job.project_id:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "The target model version must belong to the same project as the checkpoint.",
            )
        tokenizer = db.scalar(
            select(Tokenizer).where(
                Tokenizer.id == source_job.tokenizer_id,
                Tokenizer.owner_id == owner_id,
            )
        )
        if tokenizer is None:
            raise TrainingEngineError("checkpoint_source_missing", "The checkpoint tokenizer is missing.")
        tokenizer_vocab = (
            tokenizer.actual_vocab_size
            if tokenizer.actual_vocab_size is not None
            else tokenizer.vocab_size
        )
        target_model_config = ModelConfig.model_validate(version.config).model_dump(mode="json")
        snapshot_artifact = (source_job.dataset_snapshot or {}).get("artifact") or {}
        return {
            "training_job_id": source_job.id,
            "source_job_status": source_job.status,
            "max_steps": source_job.max_steps,
            "model_id": model.id,
            "model_version_id": version.id,
            "model_version_linked_tokenizer_id": version.tokenizer_id,
            "project_id": model.project_id,
            "architecture": target_model_config["architecture"],
            "model_config": target_model_config,
            "training_config": dict(source_job.training_config or {}),
            "config_hash": source_job.config_hash,
            "strategy": source_job.strategy,
            "precision": source_job.precision,
            "device": source_job.requested_device,
            "dataset_version_id": source_job.dataset_version_id,
            "pipeline_run_id": source_job.pipeline_run_id,
            "dataset_artifact_sha256": str(snapshot_artifact.get("sha256") or ""),
            "tokenizer_id": tokenizer.id,
            "tokenizer_version": tokenizer.version,
            "tokenizer_algorithm": tokenizer.algorithm,
            "tokenizer_vocab_size": int(tokenizer_vocab),
            "tokenizer_artifact_sha256": tokenizer.artifact_sha256 or "",
            "source_model_id": source_job.model_id,
            "source_model_version_id": source_job.model_version_id,
        }

    def assess(
        self,
        db: Session,
        owner_id: str,
        checkpoint: Checkpoint,
        *,
        mode: str = "full",
        target_model_version_id: str | None = None,
        include_verification: bool = True,
    ) -> dict[str, Any]:
        manifest = dict(checkpoint.manifest or {})
        target = self._target_context(
            db,
            owner_id,
            checkpoint,
            target_model_version_id=target_model_version_id if mode == "weights_only" else None,
        )
        blockers, warnings = self.manager.validator.assess_compatibility(
            manifest, target, mode=mode
        )
        if mode == "full" and target_model_version_id and target_model_version_id != checkpoint.model_version_id:
            blockers.insert(0, "Full resume cannot switch to a different model version.")
        if mode == "weights_only":
            linked = target.get("model_version_linked_tokenizer_id")
            if linked is not None and linked != target.get("tokenizer_id"):
                blockers.append(
                    "The target model version is linked to a different tokenizer version."
                )
            if manifest.get("dataset_artifact_sha256") and target.get("dataset_artifact_sha256") != manifest.get(
                "dataset_artifact_sha256"
            ):
                # Dataset differences are warnings for weights-only; compatibility
                # does not depend on the training data.
                pass
        if include_verification:
            if checkpoint.verification_status == "failed":
                blockers.insert(
                    0,
                    "Checkpoint integrity verification failed. It cannot be used until it is re-verified successfully.",
                )
            elif checkpoint.verification_status != "verified":
                blockers.insert(
                    0,
                    "Verify checkpoint integrity before using it for resume or weights loading.",
                )
        if mode == "full" and checkpoint.checkpoint_type == "weights_only":
            # Explicitly state that weights-only checkpoints cannot restore optimizer/progress.
            if not any("weights-only" in item.lower() for item in blockers):
                blockers.insert(0, "Weights-only checkpoints cannot resume training.")
        blockers = list(dict.fromkeys(blockers))
        warnings = list(dict.fromkeys(warnings))
        return {"blockers": blockers, "warnings": warnings, "target": target}

    def verify_integrity(
        self, db: Session, owner_id: str, checkpoint: Checkpoint
    ) -> tuple[bool, list[str]]:
        self._owned_checkpoint(db, owner_id, checkpoint)
        return self.manager.verify_checkpoint(db, checkpoint)

    def load_checkpoint(
        self,
        db: Session,
        owner_id: str,
        checkpoint: Checkpoint,
        *,
        mode: str = "full",
    ) -> LoadedCheckpoint:
        self._owned_checkpoint(db, owner_id, checkpoint)
        ok, errors = self.manager.verify_checkpoint(db, checkpoint)
        if not ok:
            raise TrainingEngineError(
                "checkpoint_integrity_failed",
                "Checkpoint integrity verification failed: " + "; ".join(errors),
            )
        artifact = db.scalar(
            select(Artifact).where(
                Artifact.id == checkpoint.artifact_id,
                Artifact.owner_id == owner_id,
            )
        )
        if artifact is None:
            raise TrainingEngineError(
                "checkpoint_artifact_missing", "Checkpoint artifact metadata is missing."
            )
        try:
            store = artifact_service.get_store()
            path = store.path_for(artifact.storage_key)
            members = self.manager.storage.read_members(path)
        except (CheckpointStorageError, ValueError) as exc:
            code = getattr(exc, "code", "checkpoint_artifact_missing")
            message = getattr(exc, "message", str(exc))
            raise TrainingEngineError(code, message) from None
        if MODEL_FILE not in members:
            raise TrainingEngineError("checkpoint_member_missing", "Checkpoint model weights are missing.")
        try:
            model_state = self.serializer.load_model_weights(members[MODEL_FILE])
        except CheckpointSerializationError as exc:
            raise TrainingEngineError(exc.code, exc.message) from None
        training_state: TrainingState | None = None
        if mode == "full":
            if checkpoint.checkpoint_type != "full" or not checkpoint.resumable:
                raise TrainingEngineError(
                    "checkpoint_not_resumable",
                    "Weights-only checkpoints cannot be used for full training resume.",
                )
            if STATE_FILE not in members:
                raise TrainingEngineError("checkpoint_state_missing", "Checkpoint training state is missing.")
            try:
                payload = self.serializer.load_state_payload(
                    members[STATE_FILE],
                    members.get(STATE_TENSORS_FILE),
                )
            except CheckpointSerializationError as exc:
                raise TrainingEngineError(exc.code, exc.message) from None
            for key in (
                "contract_version",
                "job_id",
                "config_hash",
                "step",
                "epoch",
                "tokens_processed",
                "optimizer_state",
                "scheduler_state",
                "rng_state",
                "progress",
            ):
                if key not in payload:
                    raise TrainingEngineError(
                        "checkpoint_state_invalid",
                        f"Checkpoint training state is missing required field '{key}'.",
                    )
            if payload.get("contract_version") != CHECKPOINT_CONTRACT_VERSION:
                raise TrainingEngineError(
                    "checkpoint_state_invalid",
                    "Checkpoint training-state contract version is not supported.",
                )
            if (
                payload.get("config_hash") != checkpoint.config_hash
                or int(payload.get("step", -1)) != checkpoint.step
                or int(payload.get("epoch", -1)) != checkpoint.epoch
            ):
                raise TrainingEngineError(
                    "checkpoint_state_invalid",
                    "Checkpoint training state does not match its manifest and database record.",
                )
            training_state = TrainingState(
                contract_version=str(payload["contract_version"]),
                job_id=str(payload["job_id"]),
                config_hash=str(payload["config_hash"]),
                step=int(payload["step"]),
                epoch=int(payload["epoch"]),
                tokens_processed=int(payload["tokens_processed"]),
                model_state=model_state,
                optimizer_state=payload["optimizer_state"],
                scheduler_state=payload["scheduler_state"],
                scaler_state=payload.get("scaler_state"),
                rng_state=payload.get("rng_state") or {},
                progress=payload.get("progress") or {},
                metadata=payload.get("metadata") or {},
            )
        return LoadedCheckpoint(
            manifest=dict(checkpoint.manifest or {}),
            model_state=model_state,
            training_state=training_state,
            checkpoint_type=checkpoint.checkpoint_type,
        )

    def create_resumed_job(
        self,
        db: Session,
        owner_id: str,
        actor_id: str,
        checkpoint: Checkpoint,
        payload: CheckpointResumeRequest,
    ) -> TrainingJob:
        from app.engine.config import TrainingConfig
        from app.schemas.training import TrainingJobCreate
        from app.services import training_service

        self._owned_checkpoint(db, owner_id, checkpoint)
        source_job = db.scalar(
            select(TrainingJob).where(
                TrainingJob.id == checkpoint.training_job_id,
                TrainingJob.owner_id == owner_id,
            )
        )
        if source_job is None:
            raise TrainingEngineError("checkpoint_source_missing", "The source training job is missing.")
        if payload.mode == "full" and payload.model_version_id and payload.model_version_id != checkpoint.model_version_id:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Full resume cannot switch to a different model version. Use weights_only mode for a compatible model version.",
            )
        assessment = self.assess(
            db,
            owner_id,
            checkpoint,
            mode=payload.mode,
            target_model_version_id=payload.model_version_id,
            include_verification=True,
        )
        if assessment["blockers"]:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                " ".join(assessment["blockers"]),
            )
        if payload.mode == "full":
            model_id = source_job.model_id
            model_version_id = source_job.model_version_id
        else:
            target = assessment["target"]
            model_id = target["model_id"]
            model_version_id = target["model_version_id"]
        try:
            create_payload = TrainingJobCreate(
                project_id=source_job.project_id,
                model_id=model_id,
                model_version_id=model_version_id,
                dataset_version_id=source_job.dataset_version_id,
                pipeline_run_id=source_job.pipeline_run_id,
                tokenizer_id=source_job.tokenizer_id,
                strategy=source_job.strategy,
                config=TrainingConfig.model_validate(source_job.training_config),
            )
        except Exception:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "The checkpoint's training configuration is no longer valid for a resumed job.",
            ) from None
        _response, new_job_id = training_service.create_job(
            db, owner_id, actor_id, create_payload
        )
        db.expire_all()
        new_job = db.get(TrainingJob, new_job_id)
        if new_job is None:
            raise TrainingEngineError("training_job_not_found", "The resumed training job could not be loaded.")
        now = utcnow()
        new_job.resumed_from_checkpoint_id = checkpoint.id
        new_job.resume_mode = payload.mode
        if payload.mode == "full":
            new_job.current_step = checkpoint.step
            new_job.current_epoch = checkpoint.epoch
            new_job.tokens_processed = checkpoint.tokens_processed
            new_job.train_loss = checkpoint.train_loss
            new_job.validation_loss = checkpoint.validation_loss
            new_job.throughput_tokens_per_second = None
        else:
            new_job.current_step = 0
            new_job.current_epoch = 0
            new_job.tokens_processed = 0
            new_job.train_loss = None
            new_job.validation_loss = None
            new_job.throughput_tokens_per_second = None
        new_job.updated_at = now
        from app.models.job import Job

        mirror = db.get(Job, new_job.job_id)
        if mirror is not None:
            params = dict(mirror.params or {})
            params.update(
                {
                    "resumed_from_checkpoint_id": checkpoint.id,
                    "resume_mode": payload.mode,
                }
            )
            mirror.params = params
        action = "checkpoint.resumed" if payload.mode == "full" else "checkpoint.weights_loaded"
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action=action,
            resource_type="checkpoint",
            resource_id=checkpoint.id,
            summary=(
                f"Created training job {new_job.id} from {'full' if payload.mode == 'full' else 'weights-only'} "
                f"checkpoint {checkpoint.id} at step {checkpoint.step}."
            ),
            details={
                "checkpoint_id": checkpoint.id,
                "training_job_id": new_job.id,
                "source_training_job_id": checkpoint.training_job_id,
                "resume_mode": payload.mode,
                "checkpoint_step": checkpoint.step,
                "warnings": assessment["warnings"],
            },
        )
        db.commit()
        db.refresh(new_job)
        return new_job
