"""M4/M5 real PyTorch training engine.

The engine is database-free and receives a :class:`TrainingContext` from the
worker. It uses M1 model initialization, streams M3 pipeline sequences, and runs
real forward/backward passes, gradient accumulation, clipping, optimizer steps,
scheduler updates, validation, cancellation checks, and metric reporting.

M5 adds full-state restore, deterministic dataset cursor continuation, complete
RNG capture/restore, best/interval/manual/final checkpoints at safe optimizer-step
boundaries, and a final durable checkpoint when training stops after progress.
"""

from __future__ import annotations

import random
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from app.engine.config import TrainingConfig
from app.engine.training.checkpoint import (
    CHECKPOINT_CONTRACT_VERSION,
    NullCheckpointHandler,
    TrainingState,
)
from app.engine.training.context import TrainingContext
from app.engine.training.dataset_adapter import DatasetAdapter
from app.engine.training.errors import TrainingEngineError
from app.engine.training.metrics import MetricRecord, MetricsTracker
from app.engine.training.precision import PrecisionManager
from app.engine.training.registries import (
    OptimizerRegistry,
    SchedulerRegistry,
    get_trainer_registry,
)
from app.engine.training.validator import TrainingValidator
from app.schemas.model import ModelConfig


@dataclass
class TrainingResult:
    status: str = "completed"
    steps: int = 0
    epochs: int = 0
    tokens_processed: int = 0
    train_loss: float | None = None
    validation_loss: float | None = None
    elapsed_seconds: float = 0.0
    throughput_tokens_per_second: float | None = None
    dataset: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)
    precision: dict[str, Any] = field(default_factory=dict)
    metrics: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str = "max_steps"
    durable_checkpoints: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class TrainingEngine:
    def run(self, context: TrainingContext) -> TrainingResult:
        import torch  # type: ignore

        config = context.config
        model_config = ModelConfig.model_validate(context.model_config)
        trainer = get_trainer_registry().get(context.strategy)
        precision = PrecisionManager(context.device, context.precision)

        dataset = DatasetAdapter(
            context.dataset_path,
            expected_sha256=context.dataset_expected_sha256,
            sequence_length=context.sequence_length,
            strategy=context.strategy,
            vocab_size=model_config.vocab_size,
            sft_completion_only=config.sft_completion_only,
        )
        model = None
        try:
            summary = dataset.build_index()
            train_count = dataset.split_count("train")
            validation_count = dataset.split_count("validation")
            TrainingValidator.validate_dataset_key(
                train_count, validation_count
            )
            context.on_prepared(
                {
                    **summary,
                    "pad_token_id": context.pad_token_id,
                    "pad_token_fallback": context.pad_token_fallback,
                    "train_sequences": train_count,
                    "validation_sequences": validation_count,
                    "test_sequences": dataset.split_count("test"),
                }
            )

            from app.engine.training.model_adapter import ModelAdapter

            adapter = ModelAdapter(model_config, seed=config.seed, device=context.device)
            model = adapter.build()
            optimizer = OptimizerRegistry().build("adamw", model.parameters(), config)
            scheduler = SchedulerRegistry().build(config.lr_schedule, optimizer, config)
            checkpoint_handler = context.checkpoint_handler or NullCheckpointHandler()
            metrics = MetricsTracker()

            self._seed_training(torch, config.seed, context.device)
            state = {
                "step": 0,
                "epoch": 0,
                "tokens_processed": 0,
                "train_loss": None,
                "validation_loss": None,
                "best_validation_loss": None,
                "learning_rate": float(optimizer.param_groups[0]["lr"]),
                "grad_norm": None,
                "metrics": metrics,
                "last_metric_step": 0,
                "last_validation_step": 0,
                "accum_loss_weighted": 0.0,
                "accum_targets": 0,
                "accum_micro": 0,
                "started_perf": time.perf_counter(),
                "last_train_metric": None,
                "last_full_checkpoint_step": 0,
                "epoch_sequence_position": 0,
                "initial_tokens_processed": 0,
                "train_sequence_count": train_count,
            }
            resumed = False
            if context.resume_mode == "full" or context.resume_state is not None:
                if context.resume_state is None:
                    raise TrainingEngineError(
                        "checkpoint_state_missing",
                        "Full resume requires loaded checkpoint training state.",
                    )
                resume_state = context.resume_state
                if isinstance(resume_state, dict):
                    try:
                        resume_state = TrainingState(**resume_state)
                    except TypeError:
                        raise TrainingEngineError(
                            "checkpoint_state_invalid",
                            "Checkpoint training state could not be restored.",
                        ) from None
                self._restore_full_state(
                    torch,
                    context,
                    model,
                    optimizer,
                    scheduler,
                    precision,
                    state,
                    metrics,
                    resume_state,
                    train_count=train_count,
                )
                resumed = True
            elif context.resume_mode == "weights_only" or context.resume_weights_state is not None:
                if context.resume_weights_state is None:
                    raise TrainingEngineError(
                        "checkpoint_state_missing",
                        "Weights-only loading requires checkpoint model weights.",
                    )
                try:
                    model.load_state_dict(context.resume_weights_state, strict=True)
                except Exception:
                    raise TrainingEngineError(
                        "checkpoint_incompatible_weights",
                        "Checkpoint model weights are not compatible with the target model architecture.",
                    ) from None
                resumed = True
            elif context.resume_mode is not None:
                raise TrainingEngineError(
                    "checkpoint_resume_mode_invalid", "Unknown checkpoint resume mode."
                )

            context.on_status("running")
            model.train()
            self._stop_reason = "max_steps"
            has_manual_request = context.get_checkpoint_request is not None
            # M6 runtime limit enforcement. The configured job limit is capped by
            # the worker policy ceiling passed in context.runtime_limit_seconds.
            requested_limit = float(config.max_runtime_minutes) * 60.0
            if context.runtime_limit_seconds is not None:
                requested_limit = min(requested_limit, max(1.0, float(context.runtime_limit_seconds)))
            runtime_deadline = time.monotonic() + requested_limit
            runtime_limit_hit = False

            def current_lr() -> float:
                value = state["learning_rate"]
                return float(value) if value is not None else 0.0

            def perform_optimizer_step() -> None:
                nonlocal best_improved
                if state["accum_targets"] <= 0:
                    state["accum_loss_weighted"] = 0.0
                    state["accum_targets"] = 0
                    state["accum_micro"] = 0
                    return
                lr_used = float(optimizer.param_groups[0]["lr"])
                state["learning_rate"] = lr_used
                total_targets = int(state["accum_targets"])
                precision.unscale(optimizer)
                # Backward accumulated sum-of-token-loss gradients. Dividing by
                # all target tokens in the accumulation window gives the exact
                # token-weighted mean gradient, even when microbatches differ.
                if total_targets > 0:
                    for parameter in model.parameters():
                        if parameter.grad is not None:
                            parameter.grad.div_(total_targets)
                clip_norm = config.gradient_clip_norm
                max_norm = clip_norm if clip_norm > 0 else float("inf")
                grad_norm_tensor = torch.nn.utils.clip_grad_norm_(
                    [p for p in model.parameters() if p.grad is not None], max_norm
                )
                grad_norm = float(grad_norm_tensor.detach().item())
                precision.step(optimizer)
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                state["accum_micro"] = 0
                state["accum_targets"] = 0
                loss_value = state["accum_loss_weighted"] / total_targets
                state["accum_loss_weighted"] = 0.0
                state["step"] += 1
                state["train_loss"] = float(loss_value)
                state["grad_norm"] = grad_norm
                elapsed = max(time.perf_counter() - state["started_perf"], 1e-9)
                run_tokens = max(
                    0, int(state["tokens_processed"]) - int(state["initial_tokens_processed"])
                )
                throughput = run_tokens / elapsed
                progress = {
                    "step": state["step"],
                    "epoch": state["epoch"],
                    "tokens_processed": state["tokens_processed"],
                    "train_loss": state["train_loss"],
                    "validation_loss": state["validation_loss"],
                    "learning_rate": lr_used,
                    "grad_norm": grad_norm,
                    "throughput_tokens_per_second": throughput,
                    "elapsed_seconds": elapsed,
                }
                # Heartbeat, cancellation, ownership, and progress persistence.
                context.on_step(progress)

                best_improved = False
                if (
                    validation_count > 0
                    and state["step"] % config.eval_interval_steps == 0
                ):
                    val_loss, val_tokens = self._run_validation(
                        torch,
                        context,
                        model,
                        dataset,
                        trainer,
                        precision,
                        config,
                        vocab_size=model_config.vocab_size,
                        step=state["step"],
                        epoch=state["epoch"],
                    )
                    state["last_validation_step"] = state["step"]
                    if val_loss is not None:
                        state["validation_loss"] = float(val_loss)
                        previous_best = state["best_validation_loss"]
                        if previous_best is None or float(val_loss) < float(previous_best):
                            state["best_validation_loss"] = float(val_loss)
                            best_improved = True
                        record = metrics.record_validation(
                            step=state["step"],
                            epoch=state["epoch"],
                            loss=float(val_loss),
                            tokens_processed=val_tokens,
                        )
                        context.on_metric(record.as_dict())

                if (
                    state["step"] % config.logging_interval_steps == 0
                    or state["step"] == config.max_steps
                ):
                    record = metrics.record_train(
                        step=state["step"],
                        epoch=state["epoch"],
                        loss=float(state["train_loss"]),
                        learning_rate=lr_used,
                        grad_norm=grad_norm,
                        tokens_processed=state["tokens_processed"],
                        tokens_per_second=throughput,
                    )
                    state["last_metric_step"] = state["step"]
                    state["last_train_metric"] = record
                    context.on_metric(record.as_dict())

                # All checkpoint saves happen at this safe boundary: an optimizer
                # step completed, gradients are cleared, and no microbatch is
                # partially accumulated. Report cancellation/lease loss first.
                manual_request: str | None = None
                if has_manual_request:
                    manual_request = context.get_checkpoint_request()  # type: ignore[misc]
                full_trigger: str | None = None
                if best_improved:
                    full_trigger = "best"
                elif state["step"] % config.checkpoint_interval_steps == 0:
                    full_trigger = "interval"
                if full_trigger is not None:
                    self._save_checkpoint(
                        torch,
                        context,
                        checkpoint_handler,
                        model,
                        optimizer,
                        scheduler,
                        precision,
                        state,
                        config,
                        metrics,
                        trigger=full_trigger,
                        checkpoint_type="full",
                    )
                    state["last_full_checkpoint_step"] = state["step"]
                if manual_request in ("full", "weights_only"):
                    self._save_checkpoint(
                        torch,
                        context,
                        checkpoint_handler,
                        model,
                        optimizer,
                        scheduler,
                        precision,
                        state,
                        config,
                        metrics,
                        trigger="manual",
                        checkpoint_type=manual_request,
                    )
                    if manual_request == "full":
                        state["last_full_checkpoint_step"] = state["step"]
                    if context.clear_checkpoint_request is not None:
                        context.clear_checkpoint_request(manual_request)

            best_improved = False
            max_steps = config.max_steps
            max_epochs = config.max_epochs

            if state["epoch"] == 0:
                state["epoch"] = 1
            while state["step"] < max_steps and (
                max_epochs is None or state["epoch"] <= max_epochs
            ):
                if runtime_limit_hit:
                    break
                if state["epoch_sequence_position"] >= train_count:
                    if max_epochs is not None and state["epoch"] >= max_epochs:
                        self._stop_reason = "max_epochs"
                        break
                    state["epoch"] += 1
                    state["epoch_sequence_position"] = 0
                start_position = int(state["epoch_sequence_position"])
                for batch in dataset.iter_batches(
                    "train",
                    config.micro_batch_size,
                    pad_token_id=context.pad_token_id,
                    start_index=start_position,
                ):
                    if state["step"] >= max_steps:
                        break
                    if int(state["accum_micro"]) == 0 and time.monotonic() >= runtime_deadline:
                        runtime_limit_hit = True
                        self._stop_reason = "max_runtime_minutes"
                        break
                    context.on_heartbeat()
                    tensors = self._to_tensors(torch, batch, context.device)
                    with precision.autocast():
                        loss, target_count = trainer.compute_loss(
                            model, tensors, vocab_size=model_config.vocab_size
                        )
                    # Sum-of-token-loss scaling; normalized by total targets at
                    # the optimizer step for correct accumulation weighting.
                    precision.backward(loss * target_count)
                    state["accum_loss_weighted"] += float(loss.detach().item()) * target_count
                    state["accum_targets"] += target_count
                    state["accum_micro"] += 1
                    state["tokens_processed"] += int(
                        tensors["attention_mask"].sum().item()
                    )
                    batch_sequences = len(batch.get("sequence_indices") or batch["input_ids"])
                    state["epoch_sequence_position"] += batch_sequences
                    if state["accum_micro"] >= config.gradient_accumulation_steps:
                        perform_optimizer_step()
                    if state["step"] >= max_steps:
                        break
                if runtime_limit_hit:
                    break
                if state["step"] >= max_steps:
                    break
                if state["accum_micro"] > 0:
                    perform_optimizer_step()
                if state["step"] >= max_steps:
                    break
                if state["epoch_sequence_position"] >= train_count:
                    if max_epochs is not None and state["epoch"] >= max_epochs:
                        self._stop_reason = "max_epochs"
                        break
                    state["epoch"] += 1
                    state["epoch_sequence_position"] = 0
                elif max_epochs is not None and state["epoch"] >= max_epochs:
                    self._stop_reason = "max_epochs"
                    break

            if state["step"] > 0 and state["last_metric_step"] != state["step"]:
                elapsed = max(time.perf_counter() - state["started_perf"], 1e-9)
                run_tokens = max(
                    0, int(state["tokens_processed"]) - int(state["initial_tokens_processed"])
                )
                throughput = run_tokens / elapsed
                record = metrics.record_train(
                    step=state["step"],
                    epoch=state["epoch"],
                    loss=float(state["train_loss"] or 0.0),
                    learning_rate=current_lr(),
                    grad_norm=state["grad_norm"],
                    tokens_processed=state["tokens_processed"],
                    tokens_per_second=throughput,
                )
                state["last_metric_step"] = state["step"]
                context.on_metric(record.as_dict())

            if (
                validation_count > 0
                and state["step"] > 0
                and state["last_validation_step"] != state["step"]
            ):
                val_loss, val_tokens = self._run_validation(
                    torch,
                    context,
                    model,
                    dataset,
                    trainer,
                    precision,
                    config,
                    vocab_size=model_config.vocab_size,
                    step=state["step"],
                    epoch=state["epoch"],
                )
                state["last_validation_step"] = state["step"]
                if val_loss is not None:
                    state["validation_loss"] = float(val_loss)
                    previous_best = state["best_validation_loss"]
                    if previous_best is None or float(val_loss) < float(previous_best):
                        state["best_validation_loss"] = float(val_loss)
                    record = metrics.record_validation(
                        step=state["step"],
                        epoch=state["epoch"],
                        loss=float(val_loss),
                        tokens_processed=val_tokens,
                    )
                    context.on_metric(record.as_dict())

            if state["step"] > 0 and state["last_full_checkpoint_step"] != state["step"]:
                self._save_checkpoint(
                    torch,
                    context,
                    checkpoint_handler,
                    model,
                    optimizer,
                    scheduler,
                    precision,
                    state,
                    config,
                    metrics,
                    trigger="final",
                    checkpoint_type="full",
                )
                state["last_full_checkpoint_step"] = state["step"]

            elapsed = max(time.perf_counter() - state["started_perf"], 1e-9)
            run_tokens = max(
                0, int(state["tokens_processed"]) - int(state["initial_tokens_processed"])
            )
            saved_count = getattr(checkpoint_handler, "saved_count", None)
            durable_checkpoints = bool(
                getattr(checkpoint_handler, "durable", False)
                and (saved_count is None or int(saved_count) > 0)
            )
            return TrainingResult(
                steps=state["step"],
                epochs=state["epoch"],
                tokens_processed=state["tokens_processed"],
                train_loss=state["train_loss"],
                validation_loss=state["validation_loss"],
                elapsed_seconds=elapsed,
                throughput_tokens_per_second=(run_tokens / elapsed) if resumed else (state["tokens_processed"] / elapsed),
                dataset=dict(dataset.summary),
                model=adapter.summary(),
                precision=precision.metadata(),
                metrics=metrics.as_dicts(),
                stop_reason=self._stop_reason,
                durable_checkpoints=durable_checkpoints,
            )
        finally:
            dataset.close()
            if model is not None:
                del model
            if context.device.startswith("cuda"):
                try:
                    torch.cuda.empty_cache()
                except Exception:
                    pass

    @staticmethod
    def _seed_training(torch: Any, seed: int, device: str) -> None:
        random.seed(seed)
        try:
            import numpy as np  # type: ignore

            np.random.seed(seed)
        except Exception:
            pass
        torch.manual_seed(seed)
        if device.startswith("cuda") and torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        try:
            torch.use_deterministic_algorithms(True, warn_only=True)
        except Exception:
            pass
        if hasattr(torch.backends, "cudnn"):
            try:
                torch.backends.cudnn.deterministic = True
                torch.backends.cudnn.benchmark = False
            except Exception:
                pass

    @staticmethod
    def _capture_rng(torch: Any, device: str) -> dict[str, Any]:
        cuda_rng: list[Any] = []
        if device.startswith("cuda") and torch.cuda.is_available():
            try:
                cuda_rng = torch.cuda.get_rng_state_all()
            except Exception:
                cuda_rng = []
        rng_state: dict[str, Any] = {
            "torch": torch.get_rng_state(),
            "cuda": cuda_rng,
            "python": random.getstate(),
            "numpy": None,
        }
        try:
            import numpy as np  # type: ignore

            rng_state["numpy"] = np.random.get_state()
        except Exception:
            rng_state["numpy"] = None
        return rng_state

    @staticmethod
    def _restore_rng(torch: Any, rng_state: dict[str, Any], device: str) -> None:
        if not isinstance(rng_state, dict):
            raise TrainingEngineError("checkpoint_state_invalid", "Checkpoint RNG state is invalid.")
        torch_state = rng_state.get("torch")
        if torch_state is None or not isinstance(torch_state, torch.Tensor):
            raise TrainingEngineError("checkpoint_state_invalid", "Checkpoint PyTorch RNG state is missing.")
        try:
            torch.set_rng_state(torch_state.detach().cpu().to(torch.uint8))
        except Exception:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint PyTorch RNG state could not be restored."
            ) from None
        python_state = rng_state.get("python")
        if python_state is None:
            raise TrainingEngineError("checkpoint_state_invalid", "Checkpoint Python RNG state is missing.")
        try:
            random.setstate(python_state)
        except Exception:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint Python RNG state could not be restored."
            ) from None
        if device.startswith("cuda") and torch.cuda.is_available():
            cuda_rng = rng_state.get("cuda") or []
            if not cuda_rng:
                raise TrainingEngineError(
                    "checkpoint_state_invalid",
                    "Checkpoint is missing CUDA RNG state required for CUDA resume.",
                )
            try:
                torch.cuda.set_rng_state_all(cuda_rng)
            except Exception:
                raise TrainingEngineError(
                    "checkpoint_state_invalid", "Checkpoint CUDA RNG state could not be restored."
                ) from None
        numpy_state = rng_state.get("numpy")
        if numpy_state is not None:
            try:
                import numpy as np  # type: ignore

                np.random.set_state(numpy_state)
            except Exception:
                raise TrainingEngineError(
                    "checkpoint_state_invalid",
                    "Checkpoint NumPy RNG state could not be restored.",
                ) from None

    def _restore_full_state(
        self,
        torch: Any,
        context: TrainingContext,
        model: Any,
        optimizer: Any,
        scheduler: Any,
        precision: PrecisionManager,
        state: dict[str, Any],
        metrics: MetricsTracker,
        resume_state: TrainingState,
        *,
        train_count: int,
    ) -> None:
        if resume_state.contract_version != CHECKPOINT_CONTRACT_VERSION:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint training-state contract version is invalid."
            )
        if resume_state.config_hash != context.config_hash:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Checkpoint training configuration does not match this training job.",
            )
        try:
            model.load_state_dict(resume_state.model_state, strict=True)
        except Exception:
            raise TrainingEngineError(
                "checkpoint_incompatible_weights",
                "Checkpoint model weights are not compatible with the model architecture.",
            ) from None
        try:
            optimizer.load_state_dict(resume_state.optimizer_state)
        except Exception:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint optimizer state could not be restored."
            ) from None
        if context.device.startswith("cuda"):
            for parameter_state in optimizer.state.values():
                for key, value in list(parameter_state.items()):
                    if isinstance(value, torch.Tensor):
                        parameter_state[key] = value.to(context.device)
        try:
            scheduler.load_state_dict(resume_state.scheduler_state)
        except Exception:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint scheduler state could not be restored."
            ) from None
        if precision.scaler is not None:
            if resume_state.scaler_state is None:
                raise TrainingEngineError(
                    "checkpoint_state_invalid",
                    "Checkpoint is missing required gradient scaler state.",
                )
            try:
                precision.scaler.load_state_dict(resume_state.scaler_state)
            except Exception:
                raise TrainingEngineError(
                    "checkpoint_state_invalid", "Checkpoint gradient scaler state could not be restored."
                ) from None
        elif resume_state.scaler_state is not None:
            # A scaler state from FP16 CUDA cannot be applied to a non-scaler run.
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Checkpoint contains gradient scaler state but this run has no gradient scaler.",
            )
        self._restore_rng(torch, resume_state.rng_state, context.device)

        progress = resume_state.progress if isinstance(resume_state.progress, dict) else {}
        accumulation = progress.get("gradient_accumulation") or {}
        if int(accumulation.get("micro_steps_done", 1)) != 0:
            raise TrainingEngineError(
                "checkpoint_unsafe_boundary",
                "Checkpoint has partial gradient accumulation and cannot be resumed safely.",
            )
        cursor = progress.get("dataset_cursor")
        if not isinstance(cursor, dict):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint is missing its dataset cursor state."
            )
        if cursor.get("split") != "train":
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint dataset cursor does not reference the train split."
            )
        if cursor.get("artifact_sha256") != context.dataset_expected_sha256:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Checkpoint dataset cursor belongs to a different dataset artifact.",
            )
        if int(cursor.get("batch_size", 0)) != context.config.micro_batch_size:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Checkpoint dataset cursor was saved with a different micro-batch size.",
            )
        if int(cursor.get("train_sequence_count", -1)) != train_count:
            raise TrainingEngineError(
                "checkpoint_resume_incompatible",
                "Checkpoint dataset cursor does not match the training split sequence count.",
            )
        position = int(cursor.get("sequence_position", -1))
        if position < 0 or position > train_count:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint dataset cursor position is out of range."
            )
        if position < train_count and position % context.config.micro_batch_size != 0:
            raise TrainingEngineError(
                "checkpoint_unsafe_boundary",
                "Checkpoint dataset cursor is not aligned to a microbatch boundary.",
            )

        restored_metrics = progress.get("metrics") or []
        if not isinstance(restored_metrics, list):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint metric history is invalid."
            )
        for item in restored_metrics:
            if not isinstance(item, dict):
                raise TrainingEngineError(
                    "checkpoint_state_invalid", "Checkpoint metric history contains an invalid record."
                )
            try:
                record = MetricRecord(
                    kind=str(item["kind"]),
                    step=int(item["step"]),
                    epoch=int(item["epoch"]),
                    loss=float(item["loss"]),
                    learning_rate=(
                        float(item["learning_rate"])
                        if item.get("learning_rate") is not None
                        else None
                    ),
                    grad_norm=(
                        float(item["grad_norm"]) if item.get("grad_norm") is not None else None
                    ),
                    tokens_processed=int(item.get("tokens_processed") or 0),
                    tokens_per_second=(
                        float(item["tokens_per_second"])
                        if item.get("tokens_per_second") is not None
                        else None
                    ),
                )
            except (KeyError, TypeError, ValueError):
                raise TrainingEngineError(
                    "checkpoint_state_invalid", "Checkpoint metric history could not be restored."
                ) from None
            metrics.records.append(record)
            if record.kind == "train":
                metrics.latest_train = record
                state["last_train_metric"] = record
            else:
                metrics.latest_validation = record

        if int(resume_state.step) != int(progress.get("step", resume_state.step)):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint step does not match its progress metadata."
            )
        if int(resume_state.epoch) != int(progress.get("epoch", resume_state.epoch)):
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint epoch does not match its progress metadata."
            )
        if resume_state.epoch < 1:
            raise TrainingEngineError(
                "checkpoint_state_invalid", "Checkpoint epoch must be at least 1 for a full resume."
            )
        state["step"] = int(resume_state.step)
        state["epoch"] = int(resume_state.epoch)
        state["tokens_processed"] = int(resume_state.tokens_processed)
        state["initial_tokens_processed"] = int(resume_state.tokens_processed)
        state["train_loss"] = progress.get("train_loss")
        state["validation_loss"] = progress.get("validation_loss")
        state["best_validation_loss"] = progress.get("best_validation_loss")
        state["learning_rate"] = float(optimizer.param_groups[0]["lr"])
        state["grad_norm"] = progress.get("grad_norm")
        state["last_metric_step"] = int(progress.get("last_metric_step") or 0)
        state["last_validation_step"] = int(progress.get("last_validation_step") or 0)
        state["last_full_checkpoint_step"] = int(progress.get("last_checkpoint_step") or 0)
        state["epoch_sequence_position"] = position
        state["train_sequence_count"] = train_count
        state["accum_loss_weighted"] = 0.0
        state["accum_targets"] = 0
        state["accum_micro"] = 0
        state["started_perf"] = time.perf_counter()

    @staticmethod
    def _to_tensors(torch: Any, batch: dict[str, Any], device: str) -> dict[str, Any]:
        tensors: dict[str, Any] = {}
        for key in ("input_ids", "attention_mask", "labels"):
            value = batch.get(key)
            if value is not None:
                tensors[key] = torch.tensor(value, dtype=torch.long, device=device)
        return tensors

    def _run_validation(
        self,
        torch: Any,
        context: TrainingContext,
        model: Any,
        dataset: DatasetAdapter,
        trainer: Any,
        precision: PrecisionManager,
        config: TrainingConfig,
        *,
        vocab_size: int,
        step: int,
        epoch: int,
    ) -> tuple[float | None, int]:
        context.on_status("validating")
        model.eval()
        total_loss = 0.0
        total_targets = 0
        validation_tokens = 0
        try:
            with torch.no_grad():
                for batch in dataset.iter_batches(
                    "validation", config.micro_batch_size, pad_token_id=context.pad_token_id
                ):
                    context.on_heartbeat()
                    tensors = self._to_tensors(torch, batch, context.device)
                    with precision.autocast():
                        loss, target_count = trainer.compute_loss(
                            model, tensors, vocab_size=vocab_size
                        )
                    total_loss += float(loss.detach().item()) * target_count
                    total_targets += target_count
                    validation_tokens += int(tensors["attention_mask"].sum().item())
        finally:
            model.train()
        context.on_status("running")
        if total_targets <= 0:
            return None, validation_tokens
        return total_loss / total_targets, validation_tokens

    def _save_checkpoint(
        self,
        torch: Any,
        context: TrainingContext,
        handler: Any,
        model: Any,
        optimizer: Any,
        scheduler: Any,
        precision: PrecisionManager,
        state: dict[str, Any],
        config: TrainingConfig,
        metrics: MetricsTracker,
        *,
        trigger: str,
        checkpoint_type: str,
    ) -> None:
        if isinstance(handler, NullCheckpointHandler):
            handler.save(None, step=state["step"], epoch=state["epoch"], reason=trigger)  # type: ignore[arg-type]
            return
        cuda_rng: list[Any] = []
        if context.device.startswith("cuda") and torch.cuda.is_available():
            try:
                cuda_rng = torch.cuda.get_rng_state_all()
            except Exception:
                cuda_rng = []
        rng_state: dict[str, Any] = {
            "torch": torch.get_rng_state(),
            "cuda": cuda_rng,
            "python": random.getstate(),
            "numpy": None,
        }
        try:
            import numpy as np  # type: ignore

            rng_state["numpy"] = np.random.get_state()
        except Exception:
            rng_state["numpy"] = None
        progress = {
            "step": state["step"],
            "epoch": state["epoch"],
            "tokens_processed": state["tokens_processed"],
            "train_loss": state["train_loss"],
            "validation_loss": state["validation_loss"],
            "best_validation_loss": state["best_validation_loss"],
            "learning_rate": state["learning_rate"],
            "grad_norm": state["grad_norm"],
            "last_metric_step": state["last_metric_step"],
            "last_validation_step": state["last_validation_step"],
            "last_checkpoint_step": (
                state["step"] if checkpoint_type == "full" else state["last_full_checkpoint_step"]
            ),
            "dataset_cursor": {
                "split": "train",
                "epoch": state["epoch"],
                "sequence_position": state["epoch_sequence_position"],
                "train_sequence_count": state["train_sequence_count"],
                "batch_size": config.micro_batch_size,
                "deterministic_ordering": "artifact-line-offset-order",
                "artifact_sha256": context.dataset_expected_sha256,
            },
            "gradient_accumulation": {
                "configured_steps": config.gradient_accumulation_steps,
                "micro_steps_done": state["accum_micro"],
                "safe_boundary": state["accum_micro"] == 0 and state["accum_targets"] == 0,
            },
            "metrics": metrics.as_dicts(),
        }
        training_state = TrainingState(
            contract_version=CHECKPOINT_CONTRACT_VERSION,
            job_id=context.job_id,
            config_hash=context.config_hash,
            step=state["step"],
            epoch=state["epoch"],
            tokens_processed=state["tokens_processed"],
            model_state={key: value.detach().cpu() for key, value in model.state_dict().items()},
            optimizer_state=optimizer.state_dict(),
            scheduler_state=scheduler.state_dict(),
            scaler_state=precision.scaler.state_dict() if precision.scaler is not None else None,
            rng_state=rng_state,
            progress=progress,
            metadata={
                "durable": bool(getattr(handler, "durable", False)),
                "checkpoint_type": checkpoint_type,
                "trigger": trigger,
                "safe_boundary": "optimizer_step",
            },
        )
        handler.save(training_state, step=state["step"], epoch=state["epoch"], reason=trigger)
