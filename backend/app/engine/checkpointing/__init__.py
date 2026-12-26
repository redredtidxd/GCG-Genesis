"""M5 Checkpoint Manager package.

The package is import-safe without PyTorch. Torch and safetensors are imported
lazily inside serialization/loading paths so the API process stays lightweight.
"""

from app.engine.checkpointing.manifest import (
    MANIFEST_FILE,
    MODEL_FILE,
    STATE_FILE,
    STATE_TENSORS_FILE,
    CheckpointFileInfo,
    CheckpointManifest,
)
from app.engine.checkpointing.registry import (
    CHECKPOINT_FORMAT_VERSION,
    CHECKPOINT_TYPES,
    CHECKPOINT_TRIGGERS,
    CheckpointRegistry,
)

__all__ = [
    "CHECKPOINT_FORMAT_VERSION",
    "CHECKPOINT_TYPES",
    "CHECKPOINT_TRIGGERS",
    "CheckpointFileInfo",
    "CheckpointManifest",
    "CheckpointRegistry",
    "MANIFEST_FILE",
    "MODEL_FILE",
    "STATE_FILE",
    "STATE_TENSORS_FILE",
]
