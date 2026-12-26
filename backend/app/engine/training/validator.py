"""Pre-start compatibility checks shared by the API service and worker."""

from __future__ import annotations

from app.engine.config import TrainingConfig, compatibility_errors
from app.engine.registry import default_registry
from app.engine.training.errors import TrainingEngineError
from app.engine.training.registries import get_trainer_registry
from app.schemas.model import ModelConfig


class TrainingValidator:
    @staticmethod
    def validate_model_and_config(
        *,
        strategy: str,
        config: TrainingConfig,
        model_config: ModelConfig,
        model_series: str,
        tokenizer_algorithm: str,
        tokenizer_vocab_size: int,
        artifact_sequence_length: int,
        train_sequence_count: int | None,
    ) -> None:
        trainer = get_trainer_registry().get(strategy)
        spec = default_registry.get(model_config.architecture)
        if not spec.supports_family(model_series):
            raise TrainingEngineError(
                "training_architecture_incompatible",
                f"Architecture '{spec.key}' does not support the {model_series}-Series model family.",
            )
        if spec.metadata.get("trainable") is False:
            raise TrainingEngineError(
                "training_architecture_incompatible",
                f"Architecture '{spec.key}' is registered but is not trainable by the M4 engine.",
            )
        supported_strategies = spec.metadata.get("supported_strategies")
        if supported_strategies is not None and strategy not in supported_strategies:
            raise TrainingEngineError(
                "training_architecture_incompatible",
                f"Architecture '{spec.key}' does not support strategy '{strategy}'.",
            )
        errors = compatibility_errors(config, model_config)
        if errors:
            raise TrainingEngineError(
                "training_config_invalid",
                " ".join(error["message"] for error in errors),
            )
        if config.training_type not in ("pretraining", "continued_pretraining", "supervised_fine_tuning", "experimental"):
            raise TrainingEngineError("training_config_invalid", "Unsupported training_type.")
        if strategy == "sft" and config.training_type != "supervised_fine_tuning":
            raise TrainingEngineError(
                "training_config_invalid",
                "The SFT strategy requires training_type 'supervised_fine_tuning'.",
            )
        if strategy == "causal_lm" and config.training_type == "supervised_fine_tuning":
            raise TrainingEngineError(
                "training_config_invalid",
                "Causal LM training cannot use training_type 'supervised_fine_tuning'. Choose the SFT strategy.",
            )
        if config.device == "cpu" and config.precision == "fp16":
            raise TrainingEngineError(
                "training_precision_unsupported",
                "FP16 is not supported on CPU. Choose fp32, bf16, or a CUDA device.",
            )
        if config.sequence_length != artifact_sequence_length:
            raise TrainingEngineError(
                "training_sequence_length_mismatch",
                (
                    f"Training sequence_length ({config.sequence_length}) must equal the pipeline "
                    f"artifact sequence length ({artifact_sequence_length})."
                ),
            )
        if train_sequence_count is not None and train_sequence_count <= 0:
            raise TrainingEngineError(
                "training_train_split_empty",
                "The pipeline artifact has no training sequences.",
            )
        if model_config.tokenizer.kind != tokenizer_algorithm:
            raise TrainingEngineError(
                "training_tokenizer_incompatible",
                (
                    f"The model version requires a {model_config.tokenizer.kind} tokenizer, "
                    f"but the pipeline artifact used a {tokenizer_algorithm} tokenizer."
                ),
            )
        declared_vocab = model_config.tokenizer.vocab_size
        if declared_vocab != tokenizer_vocab_size:
            raise TrainingEngineError(
                "training_tokenizer_incompatible",
                (
                    f"The model version declares tokenizer vocabulary {declared_vocab:,}, "
                    f"but the pipeline tokenizer has {tokenizer_vocab_size:,} tokens."
                ),
            )
        if model_config.vocab_size < tokenizer_vocab_size:
            raise TrainingEngineError(
                "training_vocab_mismatch",
                "The model vocabulary is smaller than the pipeline tokenizer vocabulary.",
            )
        if strategy == "sft" and not trainer.key:
            raise TrainingEngineError("training_strategy_invalid", "SFT strategy is unavailable.")

    @staticmethod
    def validate_dataset_key(train_sequences: int, validation_sequences: int) -> None:
        if train_sequences <= 0:
            raise TrainingEngineError(
                "training_train_split_empty",
                "The pipeline artifact has no training sequences.",
            )
