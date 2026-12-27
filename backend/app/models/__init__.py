"""Database models. Import every model here so metadata stays complete."""

from app.models.admin_console import AdminAccount, AdminSecurityEvent, AdminSession
from app.models.artifact import Artifact
from app.models.audit import AuditEvent
from app.models.checkpoint import Checkpoint
from app.models.compute import (
    ComputeAgentToken,
    ComputeEnvironment,
    ComputeEvent,
    ComputeGpuDevice,
)
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.experiment import EvaluationRun, Experiment
from app.models.google_drive import (
    GoogleDriveConnection,
    GoogleDriveImport,
    GoogleDriveOAuthState,
)
from app.models.job import Job
from app.models.job_event import JobEvent
from app.models.model import ModelVersion, RegisteredModel
from app.models.model_initialization import ModelInitialization
from app.models.notification import Notification, NotificationPreference
from app.models.project import Project
from app.models.source_import import ImportedResource, SourceImport
from app.models.tokenizer import DatasetTokenization, Tokenizer
from app.models.training import TrainingJob, TrainingMetric
from app.models.tutorial import TutorialProgress
from app.models.user import AuthToken, User, UserSession
from app.models.worker import (
    RemoteComputeJob,
    ResourceReservation,
    Worker,
    WorkerEvent,
    WorkerToken,
)

__all__ = [
    "AdminAccount",
    "AdminSecurityEvent",
    "AdminSession",
    "Artifact",
    "AuditEvent",
    "AuthToken",
    "Checkpoint",
    "ComputeAgentToken",
    "ComputeEnvironment",
    "ComputeEvent",
    "ComputeGpuDevice",
    "Dataset",
    "DatasetPipelineRun",
    "DatasetRecord",
    "DatasetTokenization",
    "DatasetVersion",
    "EvaluationRun",
    "Experiment",
    "GoogleDriveConnection",
    "GoogleDriveImport",
    "GoogleDriveOAuthState",
    "ImportedResource",
    "Job",
    "JobEvent",
    "ModelInitialization",
    "ModelVersion",
    "Notification",
    "NotificationPreference",
    "Project",
    "RegisteredModel",
    "RemoteComputeJob",
    "ResourceReservation",
    "SourceImport",
    "Tokenizer",
    "TrainingJob",
    "TrainingMetric",
    "TutorialProgress",
    "User",
    "UserSession",
    "Worker",
    "WorkerEvent",
    "WorkerToken",
]
