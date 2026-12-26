"""Training strategy, optimizer, and scheduler registries.

The built-in causal LM and SFT strategies are real PyTorch loss strategies.
PyTorch is imported only when a strategy computes a loss or a registry builds an
optimizer/scheduler, so import-safe API modules never require torch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.engine.config import TrainingConfig, TrainingType
from app.engine.training.errors import TrainingEngineError


class TrainerAdapter(ABC):
    key: str = ""
    display_name: str = ""
    description: str = ""
    training_type: TrainingType = "pretraining"

    @abstractmethod
    def compute_loss(self, model: Any, batch: dict[str, Any], *, vocab_size: int) -> tuple[Any, int]:
        """Return ``(mean_loss, target_token_count)`` for one microbatch."""


class CausalLMTrainer(TrainerAdapter):
    key = "causal_lm"
    display_name = "Causal Language Modeling"
    description = "Next-token pretraining with shifted labels and padding masked out."
    training_type = "pretraining"

    def compute_loss(self, model: Any, batch: dict[str, Any], *, vocab_size: int) -> tuple[Any, int]:
        import torch.nn.functional as F  # type: ignore

        input_ids = batch["input_ids"]
        attention_mask = batch["attention_mask"]
        logits = model(input_ids)
        labels = input_ids.clone()
        labels = labels.masked_fill(attention_mask == 0, -100)
        shift_logits = logits[:, :-1, :].contiguous()
        shift_labels = labels[:, 1:].contiguous()
        target_count = int((shift_labels != -100).sum().item())
        if target_count == 0:
            raise TrainingEngineError(
                "training_no_target_tokens",
                "A training batch had no target tokens after padding was masked.",
            )
        loss_sum = F.cross_entropy(
            shift_logits.view(-1, vocab_size),
            shift_labels.view(-1),
            ignore_index=-100,
            reduction="sum",
        )
        return loss_sum / target_count, target_count


class SFTTrainer(TrainerAdapter):
    key = "sft"
    display_name = "Supervised Fine-Tuning"
    description = (
        "Completion-focused supervised fine-tuning using sequence labels. "
        "Prompt and padding positions with label -100 are excluded from the loss."
    )
    training_type = "supervised_fine_tuning"

    def compute_loss(self, model: Any, batch: dict[str, Any], *, vocab_size: int) -> tuple[Any, int]:
        import torch.nn.functional as F  # type: ignore

        if batch.get("labels") is None:
            raise TrainingEngineError(
                "training_sft_labels_missing",
                "SFT needs labels or a prompt_length in the training artifact. "
                "Do not train on prompt tokens by accident.",
            )
        input_ids = batch["input_ids"]
        attention_mask = batch["attention_mask"]
        labels = batch["labels"].clone()
        labels = labels.masked_fill(attention_mask == 0, -100)
        logits = model(input_ids)
        shift_logits = logits[:, :-1, :].contiguous()
        shift_labels = labels[:, 1:].contiguous()
        target_count = int((shift_labels != -100).sum().item())
        if target_count == 0:
            raise TrainingEngineError(
                "training_sft_labels_empty",
                "An SFT batch had no completion labels after prompt and padding masking.",
            )
        loss_sum = F.cross_entropy(
            shift_logits.view(-1, vocab_size),
            shift_labels.view(-1),
            ignore_index=-100,
            reduction="sum",
        )
        return loss_sum / target_count, target_count


class TrainerRegistry:
    def __init__(self) -> None:
        self._trainers: dict[str, TrainerAdapter] = {}

    def register(self, trainer: TrainerAdapter) -> TrainerAdapter:
        if not trainer.key:
            raise ValueError("A trainer strategy needs a key.")
        if trainer.key in self._trainers:
            raise ValueError(f"Trainer strategy '{trainer.key}' is already registered.")
        self._trainers[trainer.key] = trainer
        return trainer

    def get(self, key: str) -> TrainerAdapter:
        trainer = self._trainers.get(key)
        if trainer is None:
            available = ", ".join(sorted(self._trainers)) or "none"
            raise TrainingEngineError(
                "training_strategy_invalid",
                f"Training strategy '{key}' is not registered. Available strategies: {available}.",
            )
        return trainer

    def list_catalog(self) -> list[dict[str, str]]:
        return [
            {
                "key": trainer.key,
                "display_name": trainer.display_name,
                "description": trainer.description,
                "training_type": trainer.training_type,
            }
            for _, trainer in sorted(self._trainers.items())
        ]


class OptimizerRegistry:
    def __init__(self) -> None:
        self._builders: dict[str, Any] = {
            "adamw": self._build_adamw,
        }

    @staticmethod
    def _build_adamw(parameters: Any, config: TrainingConfig) -> Any:
        import torch  # type: ignore

        return torch.optim.AdamW(
            parameters,
            lr=config.learning_rate,
            betas=(config.beta1, config.beta2),
            weight_decay=config.weight_decay,
        )

    def build(self, name: str, parameters: Any, config: TrainingConfig) -> Any:
        builder = self._builders.get(name)
        if builder is None:
            raise TrainingEngineError(
                "training_optimizer_invalid",
                f"Optimizer '{name}' is not registered. Available optimizers: {', '.join(sorted(self._builders))}.",
            )
        return builder(parameters, config)

    def catalog(self) -> list[dict[str, str]]:
        return [{"key": "adamw", "display_name": "AdamW", "description": "Decoupled weight decay Adam."}]


def lr_factor(step: int, config: TrainingConfig) -> float:
    """Learning-rate multiplier for a zero-based optimizer step."""

    floor = (
        1.0
        if config.learning_rate <= 0
        else max(0.0, min(1.0, config.min_learning_rate / config.learning_rate))
    )
    warmup = config.warmup_steps
    if warmup > 0 and step < warmup:
        return max(0.0, (step + 1) / warmup)
    decay_steps = max(1, config.max_steps - warmup)
    progress = min(1.0, max(0.0, (step - warmup + 1) / decay_steps))
    if config.lr_schedule == "constant":
        return 1.0
    if config.lr_schedule == "linear":
        return floor + (1.0 - floor) * (1.0 - progress)
    # cosine
    import math

    return floor + (1.0 - floor) * 0.5 * (1.0 + math.cos(math.pi * progress))


class SchedulerRegistry:
    def build(self, name: str, optimizer: Any, config: TrainingConfig) -> Any:
        import torch  # type: ignore

        if name not in ("cosine", "linear", "constant"):
            raise TrainingEngineError(
                "training_scheduler_invalid",
                f"Scheduler '{name}' is not registered. Choose cosine, linear, or constant.",
            )
        return torch.optim.lr_scheduler.LambdaLR(
            optimizer, lr_lambda=lambda step: lr_factor(step, config)
        )

    def catalog(self) -> list[dict[str, str]]:
        return [
            {"key": "cosine", "display_name": "Cosine decay"},
            {"key": "linear", "display_name": "Linear decay"},
            {"key": "constant", "display_name": "Constant after warmup"},
        ]


def default_trainer_registry() -> TrainerRegistry:
    registry = TrainerRegistry()
    registry.register(CausalLMTrainer())
    registry.register(SFTTrainer())
    return registry


def default_optimizer_registry() -> OptimizerRegistry:
    return OptimizerRegistry()


def default_scheduler_registry() -> SchedulerRegistry:
    return SchedulerRegistry()


_TRAINERS: TrainerRegistry | None = None


def get_trainer_registry() -> TrainerRegistry:
    global _TRAINERS
    if _TRAINERS is None:
        _TRAINERS = default_trainer_registry()
    return _TRAINERS


def training_strategy_catalog() -> list[dict[str, str]]:
    return get_trainer_registry().list_catalog()
