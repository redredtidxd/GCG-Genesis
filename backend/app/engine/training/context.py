"""Training job context passed from the worker into the pure training engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.engine.config import TrainingConfig
from app.schemas.model import ModelConfig


@dataclass
class TrainingContext:
    job_id: str
    owner_id: str
    config_hash: str
    strategy: str
    config: TrainingConfig
    model_config: ModelConfig
    model_series: str
    architecture_key: str
    model_version_id: str
    dataset_version_id: str
    dataset_path: Path
    dataset_expected_sha256: str
    tokenizer_sha256: str
    sequence_length: int
    pad_token_id: int
    device: str
    precision: str
    seed: int
    on_heartbeat: Callable[[], None]
    on_step: Callable[[dict[str, Any]], None]
    on_status: Callable[[str], None]
    on_prepared: Callable[[dict[str, Any]], None]
    on_metric: Callable[[dict[str, Any]], None]
    checkpoint_handler: Any = None
    pad_token_fallback: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
    # M5 resume support. Full resume uses resume_state (a TrainingState);
    # weights-only loading supplies resume_weights_state tensors and starts fresh.
    resume_state: Any = None
    resume_weights_state: dict[str, Any] | None = None
    resume_mode: str | None = None
    get_checkpoint_request: Callable[[], str | None] | None = None
    clear_checkpoint_request: Callable[[str], None] | None = None
    # M6 runtime limit: hard wall-clock ceiling for this execution, in seconds.
    # The engine stops at the next safe optimizer boundary and saves a final
    # checkpoint when progress exists.
    runtime_limit_seconds: float | None = None
