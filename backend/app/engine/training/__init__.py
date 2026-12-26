"""Pure-Python training interfaces. Heavy PyTorch code imports lazily."""

from app.engine.training.checkpoint import (
    CHECKPOINT_CONTRACT_VERSION,
    CheckpointHandler,
    NullCheckpointHandler,
    TrainingState,
)
from app.engine.training.context import TrainingContext
from app.engine.training.errors import (
    TrainingCancelled,
    TrainingEngineError,
    TrainingLeaseLost,
)
from app.engine.training.metrics import MetricRecord, MetricsTracker

__all__ = [
    "CHECKPOINT_CONTRACT_VERSION",
    "CheckpointHandler",
    "MetricRecord",
    "MetricsTracker",
    "NullCheckpointHandler",
    "TrainingCancelled",
    "TrainingContext",
    "TrainingEngineError",
    "TrainingLeaseLost",
    "TrainingState",
]
