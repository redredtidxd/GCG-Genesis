"""WorkerScheduler: deterministic, resource-aware, policy-driven job placement.

The scheduler separates detected, available, reserved, assigned, and actually
utilized hardware. It only assigns a job when the worker is online, compatible,
and has unreserved capacity. Every rejection is recorded with a reason.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.utils import new_id, utcnow
from app.engine.config import TrainingConfig
from app.engine.training.devices import estimate_memory_mb
from app.models.training import TrainingJob
from app.models.worker import ResourceReservation, Worker
from app.schemas.model import ModelConfig
from app.schemas.worker import PriorityKey
from app.worker.events import WorkerEventManager
from app.worker.policy import WorkerPolicyManager, SchedulingPolicy

PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}
ENVIRONMENT_RANK = {"local": 0, "server": 1, "remote": 2, "external": 3}


def compute_resource_requirements(
    config: TrainingConfig, model_config: ModelConfig
) -> dict[str, Any]:
    """Deterministic resource requirements declared by a training job."""

    estimate = estimate_memory_mb(model_config, config)
    requested = (config.device or "auto").strip().lower()
    wants_gpu = requested.startswith("cuda")
    gpu_required = wants_gpu and not config.allow_cpu_fallback
    # FP16 is CUDA-only in the engine, so it counts as a GPU requirement.
    if config.precision == "fp16":
        gpu_required = True
    ram_mb = max(256, int(estimate["estimated_total_mb"]) + 256)
    return {
        "cpu_cores": 1,
        "ram_mb": ram_mb,
        "gpu_required": bool(gpu_required),
        "prefer_gpu": bool(wants_gpu or requested == "auto"),
        "gpu_count": 1 if gpu_required else 0,
        "vram_mb": int(estimate["estimated_total_mb"]) if gpu_required else 0,
        "exclusive_gpu": bool(gpu_required),
        "precision": config.precision,
        "requested_device": requested,
        "architecture": model_config.architecture,
        "estimate": estimate,
    }


def _requirements_for(job: TrainingJob) -> dict[str, Any]:
    if isinstance(job.resource_requirements, dict) and job.resource_requirements:
        return dict(job.resource_requirements)
    try:
        config = TrainingConfig.model_validate(job.training_config)
        model_config = ModelConfig.model_validate(job.model_config)
        return compute_resource_requirements(config, model_config)
    except Exception:
        return {
            "cpu_cores": 1,
            "ram_mb": 256,
            "gpu_required": False,
            "gpu_count": 0,
            "vram_mb": 0,
            "exclusive_gpu": False,
            "precision": job.precision,
            "architecture": str((job.model_config or {}).get("architecture") or ""),
        }


def _active_reservations(db: Session, worker_id: str) -> list[ResourceReservation]:
    return list(
        db.scalars(
            select(ResourceReservation).where(
                ResourceReservation.worker_id == worker_id,
                ResourceReservation.status == "active",
            )
        )
    )


def _gpu_inventory(worker: Worker) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    for item in worker.gpu_info or []:
        if not isinstance(item, dict):
            continue
        gpus.append(
            {
                "index": int(item.get("index", len(gpus))),
                "name": str(item.get("name") or "GPU")[:120],
                "memory_total_mb": int(item.get("memory_total_mb") or 0),
                "memory_used_mb": item.get("memory_used_mb"),
                "utilization_percent": item.get("utilization_percent"),
                "temperature_c": item.get("temperature_c"),
                "available": bool(item.get("available", False)),
            }
        )
    return sorted(gpus, key=lambda item: item["index"])


def worker_available_resources(
    db: Session, worker: Worker, *, now=None
) -> dict[str, Any]:
    """Compute free resources from reported capacity minus active reservations."""

    now = now or utcnow()
    reservations = _active_reservations(db, worker.id)
    used_cpu = sum(r.units for r in reservations if r.resource_type == "cpu_core")
    used_ram = sum(r.units for r in reservations if r.resource_type == "ram_mb")
    gpu_reserved: dict[int, int] = {}
    vram_reserved: dict[int, int] = {}
    for reservation in reservations:
        index = reservation.device_index
        if reservation.resource_type == "gpu":
            gpu_reserved[index if index is not None else 0] = (
                gpu_reserved.get(index if index is not None else 0, 0) + reservation.units
            )
        elif reservation.resource_type == "vram_mb":
            index = index if index is not None else 0
            vram_reserved[index] = vram_reserved.get(index, 0) + reservation.units
    gpus: list[dict[str, Any]] = []
    for gpu in _gpu_inventory(worker):
        index = gpu["index"]
        reserved_mb = vram_reserved.get(index, 0)
        free_mb = max(0, gpu["memory_total_mb"] - reserved_mb)
        busy = gpu_reserved.get(index, 0) > 0
        gpus.append(
            {
                **gpu,
                "reserved_mb": reserved_mb,
                "free_vram_mb": free_mb if worker.cuda_available else 0,
                "reserved": busy,
                "runtime_available": bool(worker.cuda_available and gpu["available"] and not busy),
            }
        )
    fresh = bool(
        worker.heartbeat_expires_at is not None and worker.heartbeat_expires_at > now
    )
    cpu_total = worker.cpu_count
    ram_total = worker.ram_total_mb
    return {
        "cpu_cores": (max(0, cpu_total - used_cpu) if cpu_total is not None else None),
        "ram_mb": (max(0, ram_total - used_ram) if ram_total is not None else None),
        "gpus": gpus,
        "reservations": reservations,
        "heartbeat_fresh": fresh,
        "note": (
            "Capacity comes from validated worker reports. Available resources subtract "
            "active reservations. GPU availability also requires PyTorch CUDA on the worker."
        ),
    }


class WorkerScheduler:
    def __init__(self) -> None:
        self.policy_manager = WorkerPolicyManager()

    def evaluate_worker(
        self,
        db: Session,
        worker: Worker,
        job: TrainingJob,
        requirements: dict[str, Any] | None = None,
        *,
        now=None,
        policy: SchedulingPolicy | None = None,
    ) -> dict[str, Any]:
        now = now or utcnow()
        policy = policy or self.policy_manager.policy()
        reqs = requirements or _requirements_for(job)
        reasons: list[str] = []
        status_ok, status_reason = self.policy_manager.worker_is_eligible_status(worker)
        if not status_ok:
            reasons.append(status_reason)
        fresh = bool(
            worker.heartbeat_expires_at is not None and worker.heartbeat_expires_at > now
        )
        if policy.require_fresh_heartbeat and not fresh:
            reasons.append("Heartbeat is missing or expired; worker is treated as offline.")
        if worker.status == "online" and not fresh:
            reasons.append("Connection status is stale.")
        if not worker.torch_installed:
            reasons.append("PyTorch is not installed on this worker.")
        architecture = str(reqs.get("architecture") or (job.model_config or {}).get("architecture") or "")
        if worker.supported_architectures and architecture not in worker.supported_architectures:
            reasons.append(f"Model architecture '{architecture}' is not supported by this worker.")
        if architecture and not worker.supported_architectures:
            reasons.append("Worker reported no supported model architectures.")
        if job.strategy not in (worker.supported_strategies or []):
            reasons.append(f"Training strategy '{job.strategy}' is not supported by this worker.")
        precision = str(reqs.get("precision") or job.precision)
        if precision not in (worker.precisions or []):
            reasons.append(f"Precision '{precision}' is not supported by this worker.")
        gpu_required = bool(reqs.get("gpu_required"))
        gpu_count = int(reqs.get("gpu_count") or (1 if gpu_required else 0))
        vram_mb = int(reqs.get("vram_mb") or 0)
        if gpu_required:
            if not worker.cuda_available:
                reasons.append("Job requires CUDA, but this worker has no available CUDA runtime.")
            inventory = [gpu for gpu in _gpu_inventory(worker) if gpu["available"]]
            if len(inventory) < max(1, gpu_count):
                reasons.append(
                    f"Job requires {max(1, gpu_count)} available GPU(s); worker reports "
                    f"{len(inventory)}."
                )

        # Workload and resource reservations.
        reserved = _active_reservations(db, worker.id)
        reserved_job_ids = {r.training_job_id for r in reserved if r.training_job_id}
        active_on_worker = db.execute(
            select(TrainingJob.id).where(
                TrainingJob.assigned_worker_id == worker.id,
                TrainingJob.status.in_(("preparing", "running", "validating", "cancelling")),
            )
        ).all()
        active_count = len({row[0] for row in active_on_worker} | reserved_job_ids)
        if active_count >= policy.max_active_jobs_per_worker:
            reasons.append(
                f"Worker already has {active_count} active job(s); policy limit is "
                f"{policy.max_active_jobs_per_worker}."
            )
        used_cpu = sum(r.units for r in reserved if r.resource_type == "cpu_core")
        used_ram = sum(r.units for r in reserved if r.resource_type == "ram_mb")
        req_cpu = int(reqs.get("cpu_cores") or 1)
        req_ram = int(reqs.get("ram_mb") or 256)
        if worker.cpu_count is None:
            reasons.append("Worker did not report CPU capacity.")
        elif worker.cpu_count - used_cpu < req_cpu:
            reasons.append(
                f"Insufficient free CPU cores: need {req_cpu}, free {max(0, worker.cpu_count - used_cpu)}."
            )
        if worker.ram_total_mb is None:
            reasons.append("Worker did not report RAM capacity.")
        elif worker.ram_total_mb - used_ram < req_ram:
            reasons.append(
                f"Insufficient free RAM: need {req_ram} MB, free "
                f"{max(0, worker.ram_total_mb - used_ram)} MB after reservations."
            )
        chosen_device: int | None = None
        if gpu_required and worker.cuda_available:
            gpu_busy = {
                (r.device_index if r.device_index is not None else 0)
                for r in reserved
                if r.resource_type == "gpu"
            }
            vram_used: dict[int, int] = {}
            for reservation in reserved:
                if reservation.resource_type == "vram_mb":
                    index = reservation.device_index if reservation.device_index is not None else 0
                    vram_used[index] = vram_used.get(index, 0) + reservation.units
            candidates = [
                gpu
                for gpu in _gpu_inventory(worker)
                if gpu["available"]
                and gpu["index"] not in gpu_busy
                and gpu["memory_total_mb"] - vram_used.get(gpu["index"], 0) >= vram_mb
            ]
            if len(candidates) < max(1, gpu_count):
                reasons.append(
                    f"Insufficient free VRAM: need {vram_mb} MB on an unreserved GPU."
                )
            else:
                chosen_device = candidates[0]["index"]

        eligible = not reasons
        if eligible:
            reasons = [
                "Compatible architecture, strategy, precision, and resources are available."
            ]
        return {
            "worker_id": worker.id,
            "name": worker.name,
            "display_name": worker.display_name,
            "status": worker.status,
            "environment": worker.environment,
            "eligible": eligible,
            "reasons": reasons,
            "gpu_device": chosen_device,
            "active_jobs": active_count,
            "free_ram_mb": (
                worker.ram_total_mb - used_ram if worker.ram_total_mb is not None else None
            ),
            "free_cpu_cores": (
                worker.cpu_count - used_cpu if worker.cpu_count is not None else None
            ),
        }

    def evaluate_job(
        self, db: Session, job: TrainingJob, *, now=None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        now = now or utcnow()
        reqs = _requirements_for(job)
        policy = self.policy_manager.policy()
        workers = list(
            db.scalars(
                select(Worker)
                .where(Worker.owner_id == job.owner_id)
                .order_by(Worker.name.asc(), Worker.id.asc())
            )
        )
        eligible: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for worker in workers:
            evaluation = self.evaluate_worker(db, worker, job, reqs, now=now, policy=policy)
            if evaluation["eligible"]:
                eligible.append(evaluation)
            else:
                rejected.append(evaluation)
        return eligible, rejected

    def choose(self, eligible: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not eligible:
            return None
        ranked = sorted(
            eligible,
            key=lambda item: (
                int(item.get("active_jobs") or 0),
                -(int(item["free_ram_mb"]) if item.get("free_ram_mb") is not None else -1),
                ENVIRONMENT_RANK.get(str(item.get("environment")), 9),
                str(item.get("name") or ""),
                str(item.get("worker_id") or ""),
            ),
        )
        return ranked[0]

    def selection_reason(
        self, chosen: dict[str, Any], eligible: list[dict[str, Any]], rejected: list[dict[str, Any]]
    ) -> str:
        return (
            f"Selected worker '{chosen['name']}' among {len(eligible)} eligible and "
            f"{len(rejected)} rejected worker(s): lowest active job count "
            f"({chosen.get('active_jobs')}), free RAM {chosen.get('free_ram_mb')} MB, "
            f"environment {chosen.get('environment')}."
        )

    def rejection_summary(self, rejected: list[dict[str, Any]]) -> str:
        if not rejected:
            return "No registered workers are available for this owner. Register and enroll a worker."
        pieces = []
        for item in rejected[:5]:
            pieces.append(f"{item['name']}: {'; '.join(item['reasons'])}")
        suffix = "" if len(rejected) <= 5 else f" (+{len(rejected) - 5} more)"
        return ("No compatible worker available: " + " | ".join(pieces) + suffix)[:300]

    def assign_job(
        self,
        db: Session,
        job: TrainingJob,
        evaluation: dict[str, Any],
        *,
        reason: str,
        commit: bool = True,
    ) -> bool:
        """Reserve resources and assign a queued job to the selected worker.

        Uses a conditional UPDATE so two concurrent scheduler passes cannot both
        assign the same queued job (PostgreSQL and SQLite).
        """

        worker_id = evaluation["worker_id"]
        reqs = _requirements_for(job)
        fence = int(job.lease_fence or 0) + 1
        now = utcnow()
        # Serialize concurrent assignments on the same worker (PostgreSQL row lock)
        # and re-check capacity after waiting for any in-flight reservation commit.
        locked_worker = db.scalar(
            select(Worker).where(Worker.id == worker_id).with_for_update()
        )
        if locked_worker is None:
            if commit:
                db.rollback()
            return False
        fresh = self.evaluate_worker(db, locked_worker, job, reqs, now=now)
        if not fresh["eligible"]:
            if commit:
                db.rollback()
            return False
        claimed = db.execute(
            update(TrainingJob)
            .where(
                TrainingJob.id == job.id,
                TrainingJob.status == "queued",
                TrainingJob.assigned_worker_id.is_(None),
                TrainingJob.dispatch_requested.is_(True),
                TrainingJob.cancel_requested.is_(False),
            )
            .values(
                assigned_worker_id=worker_id,
                schedule_reason=reason[:300],
                lease_fence=fence,
                updated_at=now,
            )
        )
        if int(claimed.rowcount or 0) != 1:
            if commit:
                db.rollback()
            return False
        # Release any prior active reservations for this job before reserving.
        self.release_job_reservations(db, job.id, "reassigned", commit=False)
        reservations = [
            ("cpu_core", int(reqs.get("cpu_cores") or 1), None),
            ("ram_mb", int(reqs.get("ram_mb") or 256), None),
        ]
        if reqs.get("gpu_required"):
            device_index = evaluation.get("gpu_device")
            reservations.append(("gpu", int(reqs.get("gpu_count") or 1), device_index))
            if int(reqs.get("vram_mb") or 0) > 0:
                reservations.append(("vram_mb", int(reqs["vram_mb"]), device_index))
        for resource_type, units, device_index in reservations:
            db.add(
                ResourceReservation(
                    id=new_id(),
                    owner_id=job.owner_id,
                    worker_id=worker_id,
                    training_job_id=job.id,
                    task_kind="training",
                    resource_type=resource_type,
                    units=max(1, int(units)),
                    device_index=device_index,
                    fencing_token=fence,
                    status="active",
                    created_at=utcnow(),
                )
            )
        WorkerEventManager.job_event(
            db,
            owner_id=job.owner_id,
            project_id=job.project_id,
            training_job_id=job.id,
            job_id=job.job_id,
            worker_id=worker_id,
            event_type="job.assigned",
            summary=f"Scheduler assigned training job {job.id} to worker '{evaluation['name']}'.",
            details={
                "worker_id": worker_id,
                "worker_name": evaluation["name"],
                "reason": reason,
                "requirements": reqs,
                "gpu_device": evaluation.get("gpu_device"),
            },
        )
        if commit:
            db.commit()
            db.refresh(job)
        return True

    def try_assign_job(
        self, db: Session, job: TrainingJob, *, commit: bool = True
    ) -> dict[str, Any] | None:
        """Evaluate and assign one queued dispatched job if possible."""

        if (
            job.status != "queued"
            or not job.dispatch_requested
            or job.cancel_requested
            or job.assigned_worker_id
        ):
            return None
        now = utcnow()
        eligible, rejected = self.evaluate_job(db, job, now=now)
        if eligible:
            owner_ok, owner_reason = self.policy_manager.owner_can_use_worker(db, job.owner_id)
            if not owner_ok:
                summary = (owner_reason or "Owner policy limit reached.")[:300]
                if job.schedule_reason != summary:
                    job.schedule_reason = summary
                    job.updated_at = now
                    WorkerEventManager.job_event(
                        db,
                        owner_id=job.owner_id,
                        project_id=job.project_id,
                        training_job_id=job.id,
                        job_id=job.job_id,
                        event_type="job.scheduling_waiting",
                        summary=f"Training job {job.id} is waiting: {summary}",
                        details={"reason": summary},
                    )
                    if commit:
                        db.commit()
                return None
            chosen = self.choose(eligible)
            if chosen is not None:
                reason = self.selection_reason(chosen, eligible, rejected)
                if self.assign_job(db, job, chosen, reason=reason, commit=commit):
                    return {"worker": chosen, "eligible": eligible, "rejected": rejected, "reason": reason}
                return None
        summary = self.rejection_summary(rejected)
        if job.schedule_reason != summary:
            job.schedule_reason = summary
            job.updated_at = now
            WorkerEventManager.job_event(
                db,
                owner_id=job.owner_id,
                project_id=job.project_id,
                training_job_id=job.id,
                job_id=job.job_id,
                event_type="job.scheduling_waiting",
                summary=f"Training job {job.id} is waiting for a compatible worker.",
                details={"reason": summary, "rejected_workers": rejected},
            )
            if commit:
                db.commit()
        return None

    def assign_queued_jobs(self, db: Session, *, owner_id: str | None = None, limit: int = 50) -> int:
        """Best-effort scheduler pass in priority order with fair owner ordering."""

        from app.worker.leases import priority_rank_case

        conditions = [
            TrainingJob.status == "queued",
            TrainingJob.dispatch_requested.is_(True),
            TrainingJob.cancel_requested.is_(False),
            TrainingJob.assigned_worker_id.is_(None),
        ]
        if owner_id:
            conditions.append(TrainingJob.owner_id == owner_id)
        jobs = list(
            db.scalars(
                select(TrainingJob)
                .where(*conditions)
                .order_by(
                    priority_rank_case(), TrainingJob.created_at.asc(), TrainingJob.id.asc()
                )
                .limit(max(1, min(limit, 200)))
            )
        )
        # Fairness: among queued jobs of different owners, process owners with
        # fewer active jobs first while preserving priority inside each owner.
        if jobs:
            active_by_owner: dict[str, int] = {}
            for job in jobs:
                if job.owner_id not in active_by_owner:
                    active_by_owner[job.owner_id] = self.policy_manager.owner_active_jobs(
                        db, job.owner_id
                    )
            jobs.sort(
                key=lambda job: (
                    PRIORITY_RANK.get(job.priority, 1),
                    active_by_owner.get(job.owner_id, 0),
                    job.created_at,
                    job.id,
                )
            )
        assigned = 0
        for job in jobs:
            try:
                result = self.try_assign_job(db, job, commit=True)
            except OperationalError:
                # SQLite can surface a transient write-lock error between two
                # concurrent passes; the conditional assignment prevents double
                # assignment and the next pass retries cleanly.
                db.rollback()
                continue
            if result is not None:
                assigned += 1
        return assigned

    def release_job_reservations(
        self,
        db: Session,
        training_job_id: str,
        reason: str,
        *,
        status: str = "released",
        commit: bool = True,
    ) -> int:
        now = utcnow()
        result = db.execute(
            update(ResourceReservation)
            .where(
                ResourceReservation.training_job_id == training_job_id,
                ResourceReservation.status == "active",
            )
            .values(status=status, released_at=now, release_reason=reason[:120])
        )
        if commit:
            db.commit()
        return int(result.rowcount or 0)

    def release_worker_reservations(
        self,
        db: Session,
        worker_id: str,
        reason: str,
        *,
        status: str = "expired",
        commit: bool = True,
    ) -> int:
        now = utcnow()
        result = db.execute(
            update(ResourceReservation)
            .where(
                ResourceReservation.worker_id == worker_id,
                ResourceReservation.status == "active",
            )
            .values(status=status, released_at=now, release_reason=reason[:120])
        )
        if commit:
            db.commit()
        return int(result.rowcount or 0)

    def reconcile_reservations(self, db: Session, *, owner_id: str | None = None) -> int:
        """Release reservations for terminal jobs and unassign jobs from dead workers."""

        now = utcnow()
        conditions = [ResourceReservation.status == "active"]
        if owner_id:
            conditions.append(ResourceReservation.owner_id == owner_id)
        reservations = list(db.scalars(select(ResourceReservation).where(*conditions)))
        changed = 0
        for reservation in reservations:
            if reservation.training_job_id:
                job = db.get(TrainingJob, reservation.training_job_id)
                if job is None or job.status in ("completed", "failed", "cancelled", "interrupted"):
                    reservation.status = "released"
                    reservation.released_at = now
                    reservation.release_reason = (
                        "job_terminal" if job is not None else "job_missing"
                    )
                    changed += 1
            worker = db.get(Worker, reservation.worker_id)
            if worker is not None and (
                worker.status in ("offline", "revoked", "disabled")
                or worker.heartbeat_expires_at is None
                or worker.heartbeat_expires_at <= now
            ):
                reservation.status = "expired"
                reservation.released_at = now
                reservation.release_reason = "worker_unavailable"
                changed += 1
        if changed:
            db.commit()
        # Unassign queued jobs whose assigned worker is dead or in maintenance.
        queued = list(
            db.scalars(
                select(TrainingJob).where(
                    TrainingJob.status == "queued",
                    TrainingJob.assigned_worker_id.is_not(None),
                )
            )
        )
        for job in queued:
            worker = db.get(Worker, job.assigned_worker_id)
            dead = worker is None or worker.status in (
                "offline",
                "revoked",
                "disabled",
                "draining",
            ) or worker.maintenance_mode or (
                worker.heartbeat_expires_at is None or worker.heartbeat_expires_at <= now
            )
            if dead:
                job.assigned_worker_id = None
                job.schedule_reason = "Previous worker became unavailable; job returned to queue."
                job.updated_at = now
                WorkerEventManager.job_event(
                    db,
                    owner_id=job.owner_id,
                    project_id=job.project_id,
                    training_job_id=job.id,
                    job_id=job.job_id,
                    event_type="job.requeued",
                    summary=f"Training job {job.id} returned to the queue because its worker became unavailable.",
                    details={"previous_worker_id": worker.id if worker else None},
                )
                changed += 1
        if changed:
            db.commit()
        return changed

    def queue_snapshot(
        self, db: Session, owner_id: str, *, limit: int = 50
    ) -> dict[str, Any]:
        """Live scheduler view: pending jobs with eligible/rejected workers and reasons."""

        from app.models.model import ModelVersion, RegisteredModel
        from app.worker.leases import priority_rank_case

        now = utcnow()
        workers = list(
            db.scalars(
                select(Worker)
                .where(Worker.owner_id == owner_id)
                .order_by(Worker.name.asc(), Worker.id.asc())
            )
        )
        online_workers = sum(
            1
            for worker in workers
            if worker.status == "online"
            and worker.enabled
            and not worker.maintenance_mode
            and worker.heartbeat_expires_at is not None
            and worker.heartbeat_expires_at > now
        )
        jobs = list(
            db.scalars(
                select(TrainingJob)
                .where(
                    TrainingJob.owner_id == owner_id,
                    TrainingJob.status == "queued",
                )
                .order_by(
                    priority_rank_case(), TrainingJob.created_at.asc(), TrainingJob.id.asc()
                )
                .limit(max(1, min(limit, 100)))
            )
        )
        active_jobs = list(
            db.scalars(
                select(TrainingJob)
                .where(
                    TrainingJob.owner_id == owner_id,
                    TrainingJob.status.in_(("preparing", "running", "validating", "cancelling")),
                )
                .order_by(TrainingJob.created_at.asc())
                .limit(100)
            )
        )
        items: list[dict[str, Any]] = []
        total = len(jobs) + len(active_jobs)
        position = 0
        for job in jobs:
            position += 1
            model = db.get(RegisteredModel, job.model_id)
            version = db.get(ModelVersion, job.model_version_id)
            reqs = _requirements_for(job)
            eligible, rejected = self.evaluate_job(db, job, now=now)
            chosen = self.choose(eligible)
            owner_ok, owner_reason = self.policy_manager.owner_can_use_worker(db, owner_id)
            if eligible and not owner_ok:
                selection = (owner_reason or "Owner policy limit reached.")[:300]
            else:
                selection = (
                    self.selection_reason(chosen, eligible, rejected)
                    if chosen is not None
                    else self.rejection_summary(rejected)
                )
            items.append(
                {
                    "training_job_id": job.id,
                    "job_id": job.job_id,
                    "model_name": model.name if model else "Unknown model",
                    "model_version": version.version if version else "",
                    "strategy": job.strategy,
                    "status": job.status,
                    "priority": job.priority if job.priority in PRIORITY_RANK else "normal",
                    "dispatch_requested": bool(job.dispatch_requested),
                    "queue_position": position,
                    "waiting_seconds": round(max(0.0, (now - job.created_at).total_seconds()), 1),
                    "resource_requirements": reqs,
                    "assigned_worker_id": job.assigned_worker_id,
                    "schedule_reason": job.schedule_reason,
                    "eligible_workers": eligible,
                    "rejected_workers": rejected,
                    "selection_reason": selection,
                    "created_at": job.created_at,
                }
            )
        for job in active_jobs:
            model = db.get(RegisteredModel, job.model_id)
            version = db.get(ModelVersion, job.model_version_id)
            reqs = _requirements_for(job)
            items.append(
                {
                    "training_job_id": job.id,
                    "job_id": job.job_id,
                    "model_name": model.name if model else "Unknown model",
                    "model_version": version.version if version else "",
                    "strategy": job.strategy,
                    "status": job.status,
                    "priority": job.priority if job.priority in PRIORITY_RANK else "normal",
                    "dispatch_requested": bool(job.dispatch_requested),
                    "queue_position": None,
                    "waiting_seconds": 0.0,
                    "resource_requirements": reqs,
                    "assigned_worker_id": job.assigned_worker_id,
                    "schedule_reason": job.schedule_reason,
                    "eligible_workers": [],
                    "rejected_workers": [],
                    "selection_reason": None,
                    "created_at": job.created_at,
                }
            )
        return {
            "items": items,
            "total": total,
            "online_workers": online_workers,
            "policy": self.policy_manager.policy().as_dict(),
        }
