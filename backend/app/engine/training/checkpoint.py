"""Checkpoint interface and serializable training-state contract.

M4 defined the boundary; M5 implements the durable Checkpoint Manager in
``app.engine.checkpointing``. The pure engine still accepts any handler that
implements :class:`CheckpointHandler`, including in-memory test handlers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

CHECKPOINT_CONTRACT_VERSION = "genesis.training_state.v1"


@dataclass
class TrainingState:
    contract_version: str
    job_id: str
    config_hash: str
    step: int
    epoch: int
    tokens_processed: int
    model_state: dict[str, Any]
    optimizer_state: dict[str, Any]
    scheduler_state: dict[str, Any]
    scaler_state: dict[str, Any] | None
    rng_state: dict[str, Any]
    progress: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def required_component_names(self) -> tuple[str, ...]:
        return (
            "model_state",
            "optimizer_state",
            "scheduler_state",
            "scaler_state",
            "rng_state",
            "progress",
        )


class CheckpointHandler(Protocol):
    """Boundary implemented by the durable M5 handler. Handler failures never
    modify previously stored checkpoints or source artifacts."""

    def save(self, state: TrainingState, *, step: int, epoch: int, reason: str) -> None: ...


class NullCheckpointHandler:
    """Explicit no-op handler for direct engine tests that do not need persistence."""

    durable = False

    def __init__(self) -> None:
        self.requests = 0

    def save(self, state: TrainingState, *, step: int, epoch: int, reason: str) -> None:
        self.requests += 1
        # Intentionally no file or database write.
