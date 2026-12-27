import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Play,
  Plus,
  RefreshCw,
  Square,
  Workflow,
} from 'lucide-react';

import { CheckpointPanel } from '@/components/training/CheckpointPanel';
import { LiveTrainingPanel } from '@/components/training/LiveTrainingPanel';
import { LossChart } from '@/components/training/LossChart';
import { TrainingJobModal } from '@/components/training/TrainingJobModal';
import { CompatibilityPanel } from '@/components/workers/CompatibilityPanel';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, trainingApi, workersApi } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { formatBytes, formatDateTime, formatNumber } from '@/lib/format';
import {
  PRECISION_LABELS,
  SCHEDULE_LABELS,
  STRATEGY_LABELS,
  TRAINING_STATUS_LABELS,
  TRAINING_STATUS_TONES,
  formatLoss,
  formatThroughput,
  isTrainingActive,
} from '@/lib/training';
import type {
  Checkpoint,
  CheckpointDetail,
  CheckpointStorageResponse,
  CheckpointType,
  TrainingCapabilitiesResponse,
  TrainingJob,
  TrainingJobConfigResponse,
  TrainingJobCreate,
  TrainingJobErrorsResponse,
  TrainingMetricsResponse,
  WorkerResponse,
} from '@/lib/types';

function errorMessage(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError || caught instanceof Error) return caught.message;
  return fallback;
}

function friendlyError(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError && caught.code) {
    return `${caught.message} (${caught.code})`;
  }
  return errorMessage(caught, fallback);
}

function workerStatusTone(
  status: WorkerResponse['status'],
): 'success' | 'warning' | 'danger' | 'neutral' {
  if (status === 'online') return 'success';
  if (status === 'pending' || status === 'draining') return 'warning';
  if (status === 'revoked') return 'danger';
  return 'neutral';
}

function formatWorkerMb(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Not reported';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB`;
  return `${formatNumber(value)} MB`;
}

function ProgressBar({ percent, label }: { percent: number; label: string }) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(percent) ? percent : 0));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(clamped)}
      className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
    >
      <div
        className="h-full rounded-full bg-accent transition-[width] duration-500 motion-reduce:transition-none"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

function HardwareCard({
  label,
  hint,
  children,
}: {
  label: string;
  hint: string;
  children: ReactNode;
}) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <p className="font-mono text-[9.5px] font-medium uppercase tracking-[0.12em] text-faint">
        {label}
      </p>
      <div className="mt-1.5 text-[12.5px] leading-5 text-subtle">{children}</div>
      <p className="mt-1.5 text-[11px] leading-4 text-faint">{hint}</p>
    </div>
  );
}

function MetricTile({
  label,
  value,
  hint,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
}) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <p className="font-mono text-[9.5px] font-medium uppercase tracking-[0.12em] text-faint">
        {label}
      </p>
      <p className="mt-1 font-mono text-[17px] font-medium leading-6 tracking-[-0.01em] text-ink">
        {value}
      </p>
      {hint ? <p className="mt-0.5 text-[11px] leading-4 text-faint">{hint}</p> : null}
    </div>
  );
}

function JsonDetails({ title, value }: { title: string; value: unknown }) {
  if (value === null || value === undefined) {
    return (
      <div className="rounded-md border border-line bg-canvas px-3 py-2 text-[11.5px] text-faint">
        {title}: not recorded.
      </div>
    );
  }
  return (
    <details className="rounded-md border border-line bg-canvas">
      <summary className="cursor-pointer list-none px-3 py-2 text-[12px] font-medium text-subtle marker:hidden">
        {title}
      </summary>
      <pre className="max-h-[260px] overflow-auto border-t border-line px-3 py-2.5 font-mono text-[10.5px] leading-4 text-muted">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}

function ConfigSnapshot({
  config,
  job,
}: {
  config: TrainingJobConfigResponse | null;
  job: TrainingJob;
}) {
  const trainingConfig = config?.training_config ?? job.training_config;
  const modelConfig = config?.model_configuration ?? job.model_configuration;
  const rows: Array<[string, string]> = [
    ['Training type', trainingConfig.training_type],
    ['Strategy', STRATEGY_LABELS[job.strategy] ?? job.strategy],
    ['Optimizer', trainingConfig.optimizer],
    ['LR schedule', SCHEDULE_LABELS[trainingConfig.lr_schedule] ?? trainingConfig.lr_schedule],
    ['Learning rate', String(trainingConfig.learning_rate)],
    ['Minimum LR', String(trainingConfig.min_learning_rate)],
    ['Warmup steps', formatNumber(trainingConfig.warmup_steps)],
    ['Max steps', formatNumber(trainingConfig.max_steps)],
    ['Max epochs', trainingConfig.max_epochs === null ? 'Until max steps' : formatNumber(trainingConfig.max_epochs)],
    ['Weight decay', String(trainingConfig.weight_decay)],
    ['AdamW betas', `${trainingConfig.beta1}, ${trainingConfig.beta2}`],
    ['Gradient clip norm', String(trainingConfig.gradient_clip_norm)],
    ['Micro-batch size', formatNumber(trainingConfig.micro_batch_size)],
    ['Gradient accumulation', formatNumber(trainingConfig.gradient_accumulation_steps)],
    ['Effective batch', formatNumber(trainingConfig.micro_batch_size * trainingConfig.gradient_accumulation_steps)],
    ['Sequence length', formatNumber(trainingConfig.sequence_length)],
    ['Requested precision', PRECISION_LABELS[trainingConfig.precision] ?? trainingConfig.precision],
    ['Requested device', trainingConfig.device],
    ['Allow CPU fallback', trainingConfig.allow_cpu_fallback ? 'Yes (visible)' : 'No'],
    ['Seed', formatNumber(trainingConfig.seed)],
    ['Validation interval', `${formatNumber(trainingConfig.eval_interval_steps)} steps`],
    ['Logging interval', `${formatNumber(trainingConfig.logging_interval_steps)} steps`],
    ['Checkpoint boundary interval', `${formatNumber(trainingConfig.checkpoint_interval_steps)} steps`],
    ['Max runtime', `${formatNumber(trainingConfig.max_runtime_minutes)} minutes`],
    ['SFT completion-only', trainingConfig.sft_completion_only ? 'Yes' : 'No'],
    ['Resumed from checkpoint', job.resumed_from_checkpoint_id ?? 'No'],
    ['Resume mode', job.resume_mode ?? 'Not a resumed job'],
    [
      'Manual checkpoint request',
      job.checkpoint_requested
        ? `${job.checkpoint_request_type ?? 'full'} requested (pending next safe boundary)`
        : 'None pending',
    ],
  ];
  return (
    <section className="panel p-4 sm:p-5">
      <h2 className="text-[13px] font-medium text-ink">Job configuration snapshot</h2>
      <p className="mt-1 text-[12px] leading-5 text-muted">
        Recorded at queue time and frozen into the job&apos;s configuration hash{' '}
        <span className="font-mono text-[11px] text-subtle">{config?.config_hash ?? job.config_hash}</span>.
      </p>
      <dl className="mt-4 grid gap-x-6 gap-y-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map(([label, value]) => (
          <div key={label} className="min-w-0 border-b border-line/70 pb-2">
            <dt className="text-[11px] leading-4 text-faint">{label}</dt>
            <dd className="mt-0.5 break-words font-mono text-[11.5px] leading-4 text-subtle">{value}</dd>
          </div>
        ))}
      </dl>

      <h3 className="mt-6 text-[12.5px] font-medium text-ink">Model architecture snapshot</h3>
      <dl className="mt-2.5 grid gap-x-6 gap-y-2.5 sm:grid-cols-2 lg:grid-cols-4">
        {[
          ['Architecture', modelConfig.architecture],
          ['Hidden size', formatNumber(modelConfig.hidden_size)],
          ['Layers', formatNumber(modelConfig.num_layers)],
          ['Attention heads', formatNumber(modelConfig.attention_heads)],
          ['KV heads', modelConfig.num_kv_heads === null ? 'Same as attention heads' : formatNumber(modelConfig.num_kv_heads)],
          ['Feed-forward size', formatNumber(modelConfig.feed_forward_size)],
          ['Context length', formatNumber(modelConfig.context_length)],
          ['Vocabulary size', formatNumber(modelConfig.vocab_size)],
          ['Positional encoding', modelConfig.positional_encoding],
          ['Norm', modelConfig.norm],
          ['Activation', modelConfig.activation],
          ['Tied embeddings', modelConfig.tie_embeddings ? 'Yes' : 'No'],
          ['Tokenizer kind', modelConfig.tokenizer.kind],
          ['Tokenizer vocabulary', formatNumber(modelConfig.tokenizer.vocab_size)],
          ['Model architecture key', job.architecture],
        ].map(([label, value]) => (
          <div key={label} className="min-w-0 border-b border-line/70 pb-2">
            <dt className="text-[11px] leading-4 text-faint">{label}</dt>
            <dd className="mt-0.5 break-words font-mono text-[11.5px] leading-4 text-subtle">{value}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-5 grid gap-2 lg:grid-cols-2">
        <JsonDetails title="Model snapshot (raw)" value={config?.model_snapshot ?? null} />
        <JsonDetails title="Dataset snapshot (raw)" value={config?.dataset_snapshot ?? job.dataset_summary ?? null} />
        <JsonDetails title="Strategy snapshot (raw)" value={config?.strategy_snapshot ?? null} />
        <JsonDetails title="Reproducibility metadata" value={config?.reproducibility ?? job.reproducibility ?? null} />
      </div>
    </section>
  );
}

export function TrainingPage() {
  const { push } = useToast();
  const [capabilities, setCapabilities] = useState<TrainingCapabilitiesResponse | null>(null);
  const [capabilitiesLoading, setCapabilitiesLoading] = useState(true);
  const [capabilitiesError, setCapabilitiesError] = useState<string | null>(null);
  const [workers, setWorkers] = useState<WorkerResponse[]>([]);
  const [workersLoading, setWorkersLoading] = useState(true);
  const [workersError, setWorkersError] = useState<string | null>(null);

  const [jobs, setJobs] = useState<TrainingJob[]>([]);
  const [totalJobs, setTotalJobs] = useState(0);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  const [metrics, setMetrics] = useState<TrainingMetricsResponse | null>(null);
  const [config, setConfig] = useState<TrainingJobConfigResponse | null>(null);
  const [errorsMeta, setErrorsMeta] = useState<TrainingJobErrorsResponse | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [checkpointTotal, setCheckpointTotal] = useState(0);
  const [checkpointStorage, setCheckpointStorage] = useState<CheckpointStorageResponse | null>(null);
  const [checkpointsLoading, setCheckpointsLoading] = useState(false);
  const [checkpointsError, setCheckpointsError] = useState<string | null>(null);
  const [checkpointDetail, setCheckpointDetail] = useState<CheckpointDetail | null>(null);
  const [checkpointDetailLoading, setCheckpointDetailLoading] = useState(false);
  const [checkpointBusy, setCheckpointBusy] = useState<{ kind: string; id: string } | null>(null);
  const [deleteCheckpointTarget, setDeleteCheckpointTarget] = useState<Checkpoint | null>(null);
  const [resumeCheckpointTarget, setResumeCheckpointTarget] = useState<{
    checkpoint: Checkpoint;
    mode: CheckpointType;
  } | null>(null);

  const [reloadTick, setReloadTick] = useState(0);
  const [pollTick, setPollTick] = useState(0);
  const lastJobRef = useRef<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createFields, setCreateFields] = useState<Record<string, string>>({});

  const [action, setAction] = useState<{ kind: 'start' | 'cancel'; jobId: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<TrainingJob | null>(null);

  const requestReload = () => {
    setReloadTick((tick) => tick + 1);
    setPollTick((tick) => tick + 1);
  };

  useEffect(() => {
    const controller = new AbortController();
    trainingApi
      .capabilities(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setCapabilities(response);
        setCapabilitiesError(null);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setCapabilitiesError(friendlyError(caught, 'Training capabilities could not be loaded.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setCapabilitiesLoading(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setWorkersLoading(true);
    workersApi
      .list({ limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setWorkers(response.items);
        setWorkersError(null);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setWorkersError(friendlyError(caught, 'Workers could not be loaded.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setWorkersLoading(false);
      });
    return () => controller.abort();
  }, [reloadTick]);

  useEffect(() => {
    const controller = new AbortController();
    trainingApi
      .listJobs({ limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setJobs(response.items);
        setTotalJobs(response.total);
        setListError(null);
        setSelectedJobId((current) =>
          current && response.items.some((item) => item.id === current)
            ? current
            : (response.items[0]?.id ?? null),
        );
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setListError(friendlyError(caught, 'Training jobs could not be loaded.'));
      })
      .finally(() => {
        if (controller.signal.aborted) return;
        setJobsLoading(false);
        setRefreshing(false);
      });
    return () => controller.abort();
  }, [reloadTick, pollTick]);

  const shouldPoll = jobs.some(
    (job) =>
      ['preparing', 'running', 'validating', 'cancelling'].includes(job.status) ||
      (job.status === 'queued' && job.dispatch_requested),
  );
  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => setPollTick((tick) => tick + 1), 1500);
    return () => window.clearInterval(timer);
  }, [shouldPoll]);

  useEffect(() => {
    if (!selectedJobId) {
      lastJobRef.current = null;
      setMetrics(null);
      setConfig(null);
      setErrorsMeta(null);
      setMetricsError(null);
      setCheckpoints([]);
      setCheckpointTotal(0);
      setCheckpointDetail(null);
      setCheckpointsError(null);
      setCheckpointsLoading(false);
      setDetailLoading(false);
      return;
    }
    const switching = lastJobRef.current !== selectedJobId;
    if (switching) {
      lastJobRef.current = selectedJobId;
      setMetrics(null);
      setConfig(null);
      setErrorsMeta(null);
      setMetricsError(null);
      setCheckpoints([]);
      setCheckpointTotal(0);
      setCheckpointDetail(null);
      setCheckpointsError(null);
      setCheckpointsLoading(true);
      setDetailLoading(true);
    }
    const controller = new AbortController();
    const jobId = selectedJobId;
    Promise.allSettled([
      trainingApi.metrics(jobId, { limit: 500, signal: controller.signal }),
      trainingApi.config(jobId, controller.signal),
      trainingApi.errors(jobId, controller.signal),
      trainingApi.listCheckpoints({
        training_job_id: jobId,
        limit: 100,
        signal: controller.signal,
      }),
      trainingApi.checkpointStorage(controller.signal),
    ]).then(([metricsResult, configResult, errorsResult, checkpointsResult, storageResult]) => {
      if (controller.signal.aborted) return;
      if (metricsResult.status === 'fulfilled') {
        setMetrics(metricsResult.value);
        setMetricsError(null);
      } else {
        setMetricsError(
          friendlyError(metricsResult.reason, 'Training metrics could not be loaded.'),
        );
      }
      if (configResult.status === 'fulfilled') {
        setConfig(configResult.value);
      }
      if (errorsResult.status === 'fulfilled') {
        setErrorsMeta(errorsResult.value);
      }
      if (checkpointsResult.status === 'fulfilled') {
        setCheckpoints(checkpointsResult.value.items);
        setCheckpointTotal(checkpointsResult.value.total);
        setCheckpointsError(null);
      } else {
        setCheckpointsError(
          friendlyError(checkpointsResult.reason, 'Checkpoints could not be loaded.'),
        );
      }
      if (storageResult.status === 'fulfilled') {
        setCheckpointStorage(storageResult.value);
      }
      setDetailLoading(false);
      setCheckpointsLoading(false);
    });
    return () => controller.abort();
  }, [selectedJobId, reloadTick, pollTick]);

  const selectedJob = jobs.find((job) => job.id === selectedJobId) ?? null;
  const onlineWorkers = workers.filter((worker) => worker.status === 'online');
  const trainingReadyWorkers = onlineWorkers.filter(
    (worker) =>
      worker.enabled &&
      !worker.maintenance_mode &&
      worker.hardware.torch_installed,
  );
  const errorCode = errorsMeta?.error_code ?? selectedJob?.error_code ?? null;
  const errorMessageText = errorsMeta?.error_message ?? selectedJob?.error_message ?? null;
  const errorDetails = errorsMeta?.error_details ?? selectedJob?.error_details ?? null;
  const recentMetrics = [...(metrics?.items ?? [])].slice(-80);
  const latestTrainMetric = [...(metrics?.items ?? [])]
    .reverse()
    .find((metric) => metric.kind === 'train' && metric.learning_rate !== null);
  const resultMeta = selectedJob?.result_metadata ?? null;
  const stopReason =
    resultMeta && typeof resultMeta.stop_reason === 'string' ? resultMeta.stop_reason : null;
  const completedEpochs =
    resultMeta && typeof resultMeta.epochs === 'number' ? resultMeta.epochs : null;

  const openCreate = () => {
    setCreateError(null);
    setCreateFields({});
    setModalOpen(true);
  };

  const handleRefresh = () => {
    setRefreshing(true);
    requestReload();
  };

  const handleCreate = async (payload: TrainingJobCreate) => {
    setCreating(true);
    setCreateError(null);
    setCreateFields({});
    try {
      const created = await trainingApi.createJob(payload);
      setModalOpen(false);
      setSelectedJobId(created.id);
      push({
        kind: 'success',
        title: 'Training job queued',
        description: 'The job passed validation and is queued. Press Start training to dispatch it.',
      });
      requestReload();
    } catch (caught) {
      if (caught instanceof ApiError) {
        setCreateError(caught.message);
        setCreateFields(caught.fields ?? {});
      } else {
        setCreateError(errorMessage(caught, 'The training job could not be created.'));
      }
    } finally {
      setCreating(false);
    }
  };

  const handleStart = async (job: TrainingJob) => {
    setAction({ kind: 'start', jobId: job.id });
    setActionError(null);
    try {
      const updated = await trainingApi.startJob(job.id);
      setSelectedJobId(updated.id);
      push({
        kind: 'success',
        title: 'Training job dispatched',
        description:
          'The queued job is now available to the training worker. Progress appears only when real steps are reported.',
      });
      requestReload();
    } catch (caught) {
      const message = friendlyError(caught, 'The training job could not be started.');
      setActionError(message);
      push({ kind: 'error', title: 'Training job could not start', description: message });
    } finally {
      setAction(null);
    }
  };

  const handleConfirmCancel = async () => {
    if (!cancelTarget) return;
    setAction({ kind: 'cancel', jobId: cancelTarget.id });
    setActionError(null);
    try {
      const updated = await trainingApi.cancelJob(cancelTarget.id);
      setCancelTarget(null);
      setSelectedJobId(updated.id);
      push({
        kind: 'success',
        title: 'Cancellation requested',
        description:
          updated.status === 'cancelled'
            ? 'The job was cancelled before execution.'
            : 'The worker will stop at the next safe step boundary and finalize the job as cancelled.',
      });
      requestReload();
    } catch (caught) {
      throw caught instanceof Error
        ? caught
        : new Error('The training job could not be cancelled.');
    } finally {
      setAction(null);
    }
  };

  const cancelBusy = Boolean(action?.kind === 'cancel' && cancelTarget && action.jobId === cancelTarget.id);

  const replaceCheckpoint = (updated: Checkpoint) => {
    setCheckpoints((current) =>
      current.map((item) => (item.id === updated.id ? { ...item, ...updated } : item)),
    );
    setCheckpointDetail((current) =>
      current && current.id === updated.id ? { ...current, ...updated } : current,
    );
  };

  const handleRequestManual = async (type: CheckpointType) => {
    if (!selectedJob) return;
    setCheckpointBusy({ kind: 'request', id: selectedJob.id });
    try {
      const response = await trainingApi.requestManualCheckpoint(selectedJob.id, type);
      push({
        kind: 'success',
        title: 'Manual checkpoint requested',
        description: response.message,
      });
      requestReload();
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Manual checkpoint could not be requested',
        description: friendlyError(caught, 'The manual checkpoint request failed.'),
      });
    } finally {
      setCheckpointBusy(null);
    }
  };

  const handleInspectCheckpoint = async (cp: Checkpoint) => {
    setCheckpointDetailLoading(true);
    try {
      const detail = await trainingApi.getCheckpoint(cp.id);
      setCheckpointDetail(detail);
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Checkpoint details unavailable',
        description: friendlyError(caught, 'Checkpoint details could not be loaded.'),
      });
    } finally {
      setCheckpointDetailLoading(false);
    }
  };

  const handleVerifyCheckpoint = async (cp: Checkpoint) => {
    setCheckpointBusy({ kind: 'verify', id: cp.id });
    try {
      const updated = await trainingApi.verifyCheckpoint(cp.id);
      replaceCheckpoint(updated);
      if (updated.verification_status === 'verified') {
        push({
          kind: 'success',
          title: 'Checkpoint verified',
          description: 'Bundle checksum, manifest hash, file sizes, and required archive members passed verification.',
        });
      } else {
        push({
          kind: 'error',
          title: 'Checkpoint verification failed',
          description: updated.verification_error ?? 'The checkpoint bundle failed integrity verification.',
        });
      }
      requestReload();
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Checkpoint could not be verified',
        description: friendlyError(caught, 'The checkpoint verification request failed.'),
      });
    } finally {
      setCheckpointBusy(null);
    }
  };

  const handlePinCheckpoint = async (cp: Checkpoint) => {
    setCheckpointBusy({ kind: 'pin', id: cp.id });
    try {
      const updated = await trainingApi.pinCheckpoint(cp.id, !cp.pinned);
      replaceCheckpoint(updated);
      push({
        kind: 'success',
        title: updated.pinned ? 'Checkpoint pinned' : 'Checkpoint unpinned',
        description: updated.pinned
          ? 'Retention will protect this checkpoint until it is unpinned.'
          : 'This checkpoint can now be removed by retention or explicit deletion.',
      });
      requestReload();
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Checkpoint pin could not be updated',
        description: friendlyError(caught, 'The checkpoint pin request failed.'),
      });
    } finally {
      setCheckpointBusy(null);
    }
  };

  const handleConfirmDeleteCheckpoint = async () => {
    if (!deleteCheckpointTarget) return;
    const target = deleteCheckpointTarget;
    setCheckpointBusy({ kind: 'delete', id: target.id });
    try {
      await trainingApi.deleteCheckpoint(target.id);
      setDeleteCheckpointTarget(null);
      setCheckpointDetail((current) => (current?.id === target.id ? null : current));
      push({
        kind: 'success',
        title: 'Checkpoint deleted',
        description: `Deleted checkpoint at step ${target.step}; its unreferenced artifact is cleaned up.`,
      });
      requestReload();
    } finally {
      setCheckpointBusy(null);
    }
  };

  const handleConfirmResumeCheckpoint = async () => {
    if (!resumeCheckpointTarget) return;
    const { checkpoint, mode } = resumeCheckpointTarget;
    setCheckpointBusy({ kind: mode === 'full' ? 'resume' : 'weights', id: checkpoint.id });
    try {
      const newJob = await trainingApi.resumeCheckpoint(checkpoint.id, { mode });
      setResumeCheckpointTarget(null);
      setSelectedJobId(newJob.id);
      push({
        kind: 'success',
        title: mode === 'full' ? 'Resume job queued' : 'Weights-load job queued',
        description:
          mode === 'full'
            ? `Queued a new training job from step ${checkpoint.step}. Press Start training to continue.`
            : `Queued a new training job from step 0 with weights from checkpoint step ${checkpoint.step}. Press Start training to run it.`,
      });
      requestReload();
    } finally {
      setCheckpointBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Training Center · M4 Training Engine · M5 Checkpoint Manager"
        title="Training Center"
        description="Configure, queue, dispatch, and monitor real PyTorch training on M1 model initializations, M2 tokenizers, and immutable M3 pipeline artifacts. Every progress value, loss, throughput figure, and checkpoint comes from worker-reported data. Verify checkpoints, resume from full resumable state, or load weights only when compatible."
        actions={
          <>
            <Button variant="secondary" onClick={handleRefresh} loading={refreshing}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={openCreate} disabled={capabilitiesLoading && !capabilities}>
              <Plus size={15} aria-hidden="true" />
              New training job
            </Button>
          </>
        }
      />

      {capabilitiesError ? (
        <Alert variant="error">Training capabilities unavailable: {capabilitiesError}</Alert>
      ) : null}

      <section className="panel p-4 sm:p-5" aria-label="Training hardware">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-[13px] font-medium text-ink">Hardware reality check</h2>
            <p className="mt-1 text-[12px] leading-5 text-muted">
              Detected, available, assigned, and actually used are distinct states. A device is
              never shown as used until the worker reports that training execution started.
            </p>
          </div>
          {capabilities ? (
            <Badge tone="outline">checkpoint contract {capabilities.checkpoint_contract_version}</Badge>
          ) : null}
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <HardwareCard
            label="Connected workers"
            hint="Reported by Genesis Compute Agent on computers you paired. Nothing is inferred from the hosted server or browser."
          >
            {workersLoading && workers.length === 0 ? (
              <Skeleton className="h-10 w-full" />
            ) : workersError && workers.length === 0 ? (
              <p className="text-warning-bright">{workersError}</p>
            ) : workers.length === 0 ? (
              <p className="text-faint">
                No workers connected. Pair one in Workers to add CPU or GPU capacity.
              </p>
            ) : (
              <>
                <p>
                  {onlineWorkers.length} online of {workers.length} registered
                </p>
                <ul className="mt-1 space-y-1">
                  {workers.slice(0, 4).map((worker) => (
                    <li
                      key={worker.id}
                      className="flex items-start justify-between gap-2"
                    >
                      <span className="min-w-0 break-words text-[11.5px] text-muted">
                        {worker.display_name || worker.name}
                      </span>
                      <Badge tone={workerStatusTone(worker.status)}>{worker.status}</Badge>
                    </li>
                  ))}
                </ul>
                {workers.length > 4 ? (
                  <p className="mt-1 text-[11px] text-faint">
                    +{workers.length - 4} more in Workers.
                  </p>
                ) : null}
                {workersError ? (
                  <p className="mt-1 text-[11px] text-warning-bright">{workersError}</p>
                ) : null}
              </>
            )}
          </HardwareCard>

          <HardwareCard
            label="Available to your workers"
            hint="Worker-reported CPU, RAM, GPUs, CUDA, and PyTorch. GPU Watcher environments are monitoring-only."
          >
            {workersLoading && workers.length === 0 ? (
              <Skeleton className="h-10 w-full" />
            ) : trainingReadyWorkers.length === 0 ? (
              <p className="text-faint">
                {workers.length === 0
                  ? 'No worker hardware reported yet.'
                  : 'No online worker reports a ready PyTorch runtime.'}
              </p>
            ) : (
              <ul className="space-y-2">
                {trainingReadyWorkers.map((worker) => (
                  <li key={worker.id}>
                    <p className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
                      <span className="font-medium text-ink">
                        {worker.display_name || worker.name}
                      </span>
                      <Badge tone="outline">{worker.environment}</Badge>
                    </p>
                    <p className="mt-0.5 text-[11px] leading-4 text-muted">
                      {worker.hardware.cpu_count !== null
                        ? `${worker.hardware.cpu_count} CPU threads`
                        : 'CPU not reported'}{' '}
                      · {formatWorkerMb(worker.hardware.ram_total_mb)} RAM ·{' '}
                      {worker.hardware.gpus.length > 0
                        ? worker.hardware.gpus
                            .map(
                              (gpu) =>
                                `${gpu.name} (${formatWorkerMb(gpu.memory_total_mb)})`,
                            )
                            .join(', ')
                        : 'no GPU reported'}
                    </p>
                    <p className="mt-0.5 break-words font-mono text-[10px] leading-4 text-faint">
                      CUDA{' '}
                      {worker.hardware.cuda_available
                        ? worker.hardware.cuda_version ?? 'verified'
                        : 'not verified'}{' '}
                      · PyTorch{' '}
                      {worker.hardware.torch_installed
                        ? worker.hardware.torch_version ?? 'installed'
                        : 'not installed'}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </HardwareCard>

          <HardwareCard
            label="Assigned to selected job"
            hint="Set by the worker during preflight. Requested device does not mean assigned."
          >
            {selectedJob ? (
              <>
                <p className="font-mono text-[13px] text-ink">
                  {selectedJob.assigned_device ?? 'Not assigned yet'}
                </p>
                <p className="mt-1 text-[11.5px] leading-4 text-muted">
                  Requested: <span className="font-mono">{selectedJob.requested_device}</span> ·
                  precision requested{' '}
                  <span className="font-mono">
                    {PRECISION_LABELS[selectedJob.precision] ?? selectedJob.precision}
                  </span>
                </p>
              </>
            ) : (
              <p className="text-faint">Select a training job to inspect assignment.</p>
            )}
          </HardwareCard>

          <HardwareCard
            label="Actually used by training"
            hint="Only reported after the worker enters the training loop. Never inferred from assignment."
          >
            {selectedJob ? (
              selectedJob.device_used ? (
                <>
                  <p className="flex flex-wrap items-center gap-1.5 font-mono text-[13px] text-ink">
                    {selectedJob.device_used}
                    <Badge tone="success">executing</Badge>
                    {selectedJob.cpu_fallback_used ? (
                      <Badge tone="warning">CPU fallback</Badge>
                    ) : null}
                  </p>
                  <p className="mt-1 text-[11.5px] leading-4 text-muted">
                    Precision used:{' '}
                    <span className="font-mono">
                      {selectedJob.precision_used
                        ? (PRECISION_LABELS[selectedJob.precision_used] ?? selectedJob.precision_used)
                        : 'not reported'}
                    </span>
                    {selectedJob.fallback_reason ? ` · ${selectedJob.fallback_reason}` : ''}
                  </p>
                </>
              ) : (
                <p className="text-faint">
                  Not executed yet. This remains empty until the worker reports a real training
                  start.
                </p>
              )
            ) : (
              <p className="text-faint">Select a training job to inspect real execution device.</p>
            )}
          </HardwareCard>
        </div>
        <div className="mt-3 flex flex-wrap gap-3 text-[11.5px]">
          <Link
            to="/system"
            className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
          >
            Device and connected hardware
          </Link>
          <Link
            to="/workers"
            className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
          >
            Workers
          </Link>
          <Link
            to="/compute"
            className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
          >
            GPU Watcher
          </Link>
        </div>
      </section>

      <CompatibilityPanel
        refreshKey={pollTick + reloadTick}
      />

      {actionError ? <Alert variant="error">{actionError}</Alert> : null}

      <section className="panel overflow-hidden" aria-label="Training jobs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3.5 sm:px-5">
          <div>
            <h2 className="text-[13px] font-medium text-ink">Training jobs</h2>
            <p className="mt-0.5 text-[11.5px] text-faint">
              {totalJobs} job{totalJobs === 1 ? '' : 's'} · owner-scoped · active jobs poll every
              1.5 s while dispatched or running
            </p>
          </div>
          {shouldPoll ? (
            <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-accent-bright" role="status">
              <Activity size={12} aria-hidden="true" />
              Live polling
            </span>
          ) : null}
        </div>

        {listError && jobs.length > 0 ? (
          <div className="px-4 pt-3 sm:px-5">
            <Alert variant="error">{listError}</Alert>
          </div>
        ) : null}

        {jobsLoading ? (
          <div className="space-y-2 p-4 sm:p-5">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : listError && jobs.length === 0 ? (
          <EmptyState
            icon={Workflow}
            title="Training jobs unavailable"
            description={listError}
            action={
              <Button variant="secondary" onClick={handleRefresh}>
                <RefreshCw size={14} aria-hidden="true" />
                Retry
              </Button>
            }
          />
        ) : jobs.length === 0 ? (
          <EmptyState
            icon={Workflow}
            title="No training jobs yet"
            description="Create a job from a compatible model version, ready tokenizer, and completed dataset pipeline artifact. Jobs stay queued until you dispatch them, and nothing runs on your hardware without that explicit start."
            action={
              <Button onClick={openCreate} disabled={capabilitiesLoading && !capabilities}>
                <Plus size={15} aria-hidden="true" />
                New training job
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse text-left">
              <caption className="sr-only">Owner-scoped training jobs from the Genesis API</caption>
              <thead>
                <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Model and dataset</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Strategy</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Progress</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Device</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Loss</th>
                  <th scope="col" className="px-4 py-2.5 text-right font-medium sm:px-5">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {jobs.map((job) => {
                  const selected = job.id === selectedJobId;
                  const startBusy = action?.kind === 'start' && action.jobId === job.id;
                  const cancelBusyRow = action?.kind === 'cancel' && action.jobId === job.id;
                  return (
                    <tr
                      key={job.id}
                      className={selected ? 'bg-raised/70' : 'transition-colors hover:bg-raised/35'}
                    >
                      <td className="px-4 py-3 sm:px-5">
                        <button
                          type="button"
                          onClick={() => setSelectedJobId(job.id)}
                          className="block max-w-[260px] truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        >
                          {job.model_name} · {job.model_version}
                        </button>
                        <p className="mt-0.5 max-w-[260px] truncate text-[11px] text-faint">
                          {job.dataset_name} · {job.dataset_version} · run{' '}
                          <span className="font-mono">{job.pipeline_run_id.slice(0, 8)}</span>
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint" title={job.id}>
                          job {job.id.slice(0, 8)} · {formatDateTime(job.created_at)}
                        </p>
                        {job.result_metadata?.imported_historical === true ? (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            <Badge tone="outline">Imported historical</Badge>
                            <Badge tone="warning">Not Genesis-executed</Badge>
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3 py-3">
                        <p className="text-[12px] text-subtle">
                          {STRATEGY_LABELS[job.strategy] ?? job.strategy}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          {job.optimizer} · {job.lr_schedule} · {job.sequence_length} tok
                        </p>
                      </td>
                      <td className="px-3 py-3">
                        <Badge tone={TRAINING_STATUS_TONES[job.status]} dot={isTrainingActive(job.status)}>
                          {TRAINING_STATUS_LABELS[job.status]}
                        </Badge>
                        {job.result_metadata?.imported_historical === true ? (
                          <p className="mt-1">
                            <Badge tone="outline">Source-reported history</Badge>
                          </p>
                        ) : null}
                        {job.cpu_fallback_used ? (
                          <p className="mt-1">
                            <Badge tone="warning">CPU fallback</Badge>
                          </p>
                        ) : null}
                      </td>
                      <td className="w-[150px] px-3 py-3">
                        <ProgressBar
                          percent={job.progress_percent}
                          label={`Training progress for ${job.model_name} job ${job.job_id}`}
                        />
                        <p className="mt-1.5 font-mono text-[10.5px] text-muted">
                          step {formatNumber(job.current_step)} / {formatNumber(job.max_steps)}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          epoch {formatNumber(job.current_epoch)} · {job.progress_percent.toFixed(1)}%
                        </p>
                      </td>
                      <td className="px-3 py-3">
                        <p className="font-mono text-[11px] text-subtle">
                          {job.device_used ?? 'not executed yet'}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          assigned {job.assigned_device ?? '—'} · requested {job.requested_device}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          precision used {job.precision_used ?? '—'}
                        </p>
                      </td>
                      <td className="px-3 py-3 font-mono text-[10.5px] leading-4">
                        <p className="text-subtle">train {formatLoss(job.train_loss)}</p>
                        <p className="text-muted">val {formatLoss(job.validation_loss)}</p>
                        <p className="mt-0.5 text-faint">
                          {formatThroughput(job.throughput_tokens_per_second)}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-right sm:px-5">
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          {job.can_start ? (
                            <Button
                              size="sm"
                              variant="secondary"
                              loading={startBusy}
                              onClick={() => void handleStart(job)}
                            >
                              <Play size={12} aria-hidden="true" />
                              Start
                            </Button>
                          ) : null}
                          {job.can_cancel ? (
                            <Button
                              size="sm"
                              variant="dangerGhost"
                              loading={cancelBusyRow}
                              onClick={() => setCancelTarget(job)}
                            >
                              <Square size={11} aria-hidden="true" />
                              Cancel
                            </Button>
                          ) : null}
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setSelectedJobId(job.id)}
                          >
                            Inspect
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedJob ? (
        <section className="space-y-4" aria-label="Selected training job">
          <div className="panel p-4 sm:p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0">
                <p className="eyebrow">Selected job</p>
                <h2 className="mt-1 break-words text-[15px] font-semibold leading-6 tracking-[-0.01em] text-ink">
                  {selectedJob.model_name} · {selectedJob.model_version}
                </h2>
                <p className="mt-1 break-all font-mono text-[10.5px] leading-4 text-faint">
                  id {selectedJob.id} · job {selectedJob.job_id} · config {selectedJob.config_hash}
                </p>
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <Badge tone={TRAINING_STATUS_TONES[selectedJob.status]} dot>
                    {TRAINING_STATUS_LABELS[selectedJob.status]}
                  </Badge>
                  <Badge tone="outline">
                    {STRATEGY_LABELS[selectedJob.strategy] ?? selectedJob.strategy}
                  </Badge>
                  <Badge tone="outline">
                    {PRECISION_LABELS[selectedJob.precision] ?? selectedJob.precision}
                  </Badge>
                  <Badge tone="outline">{selectedJob.model_series}-Series</Badge>
                  {selectedJob.dispatch_requested ? <Badge tone="accent">dispatched</Badge> : null}
                  {selectedJob.cancel_requested ? <Badge tone="warning">cancel requested</Badge> : null}
                  {selectedJob.resume_mode ? (
                    <Badge tone="accent">
                      {selectedJob.resume_mode === 'full' ? 'full resume' : 'weights loaded'} · step{' '}
                      {selectedJob.resumed_from_checkpoint_id
                        ? selectedJob.resumed_from_checkpoint_id.slice(0, 8)
                        : '—'}
                    </Badge>
                  ) : null}
                  {selectedJob.checkpoint_requested ? (
                    <Badge tone="warning">
                      manual {selectedJob.checkpoint_request_type ?? 'full'} requested
                    </Badge>
                  ) : null}
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap gap-2">
                {selectedJob.can_start ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={action?.kind === 'start' && action.jobId === selectedJob.id}
                    onClick={() => void handleStart(selectedJob)}
                  >
                    <Play size={12} aria-hidden="true" />
                    Start training
                  </Button>
                ) : null}
                {selectedJob.can_cancel ? (
                  <Button
                    size="sm"
                    variant="dangerGhost"
                    loading={action?.kind === 'cancel' && action.jobId === selectedJob.id}
                    onClick={() => setCancelTarget(selectedJob)}
                  >
                    <Square size={11} aria-hidden="true" />
                    Cancel job
                  </Button>
                ) : null}
              </div>
            </div>

            <div className="mt-4 space-y-2">
              {selectedJob.status === 'failed' ? (
                <Alert variant="error">
                  <p className="font-medium">
                    Training failed{selectedJob.error_code ? ` · ${selectedJob.error_code}` : ''}
                  </p>
                  <p className="mt-0.5">
                    {selectedJob.error_message ?? 'The worker reported a failure without a message.'}
                  </p>
                </Alert>
              ) : null}
              {selectedJob.status === 'interrupted' ? (
                <Alert variant="warning">
                  The worker lease expired or was lost before completion. Durable checkpoints from
                  before the interruption remain listed below. If a verified full checkpoint is
                  compatible, Resume creates a new queued job from that safe step.
                </Alert>
              ) : null}
              {selectedJob.status === 'cancelling' ? (
                <Alert variant="warning">
                  Cancellation requested. The worker will stop at the next safe optimizer-step
                  boundary and finalize the job as cancelled. Any durable checkpoints already saved
                  remain listed below for verification and explicit resume.
                </Alert>
              ) : null}
              {selectedJob.status === 'cancelled' ? (
                <Alert variant="info">
                  Training was cancelled. Metrics and durable checkpoints saved before cancellation
                  remain available below. A cancelled job never continues automatically; only an
                  explicit resume of a verified full checkpoint can create a new training job.
                </Alert>
              ) : null}
              {selectedJob.cpu_fallback_used ? (
                <Alert variant="warning">
                  CPU fallback was used. Requested device{' '}
                  <span className="font-mono">{selectedJob.requested_device}</span>, executed on{' '}
                  <span className="font-mono">{selectedJob.device_used ?? 'CPU'}</span>.
                  {selectedJob.fallback_reason ? ` Reason: ${selectedJob.fallback_reason}.` : ''} CPU
                  throughput is not comparable to GPU performance.
                </Alert>
              ) : null}
            </div>

            <div className="mt-4 grid gap-4 lg:grid-cols-[1.2fr_0.8fr]">
              <div className="rounded-md border border-line bg-canvas px-4 py-3.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-[12.5px] font-medium text-ink">Training progress</h3>
                  <span className="font-mono text-[11px] text-muted">
                    {selectedJob.progress_percent.toFixed(1)}% · step{' '}
                    {formatNumber(selectedJob.current_step)} / {formatNumber(selectedJob.max_steps)} ·
                    epoch {formatNumber(selectedJob.current_epoch)}
                  </span>
                </div>
                <div className="mt-2.5">
                  <ProgressBar
                    percent={selectedJob.progress_percent}
                    label={`Detailed training progress for ${selectedJob.model_name}`}
                  />
                </div>
                <div className="mt-3 grid grid-cols-2 gap-x-5 gap-y-1.5 font-mono text-[10.5px] leading-4 text-muted sm:grid-cols-3">
                  <span>
                    started{' '}
                    {selectedJob.started_at ? formatDateTime(selectedJob.started_at) : 'not started'}
                  </span>
                  <span>
                    finished{' '}
                    {selectedJob.finished_at ? formatDateTime(selectedJob.finished_at) : '—'}
                  </span>
                  <span>attempts {formatNumber(selectedJob.attempt_count)}</span>
                  <span>tokenizer {selectedJob.tokenizer_identifier} {selectedJob.tokenizer_version}</span>
                  <span>dataset {selectedJob.dataset_name} {selectedJob.dataset_version}</span>
                  <span>stop reason {stopReason ?? '—'}</span>
                  {completedEpochs !== null ? <span>completed epochs {completedEpochs}</span> : null}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <MetricTile label="Train loss" value={formatLoss(metrics?.train_loss ?? selectedJob.train_loss)} />
                <MetricTile
                  label="Validation loss"
                  value={formatLoss(metrics?.validation_loss ?? selectedJob.validation_loss)}
                />
                <MetricTile
                  label="Tokens processed"
                  value={formatNumber(metrics?.tokens_processed ?? selectedJob.tokens_processed)}
                />
                <MetricTile
                  label="Throughput"
                  value={formatThroughput(
                    metrics?.throughput_tokens_per_second ??
                      selectedJob.throughput_tokens_per_second,
                  )}
                />
                <MetricTile
                  label="Learning rate"
                  value={
                    latestTrainMetric?.learning_rate !== null &&
                    latestTrainMetric?.learning_rate !== undefined
                      ? latestTrainMetric.learning_rate.toExponential(3)
                      : '—'
                  }
                  hint="Latest reported train metric"
                />
                <MetricTile
                  label="Grad norm"
                  value={
                    latestTrainMetric?.grad_norm !== null &&
                    latestTrainMetric?.grad_norm !== undefined
                      ? latestTrainMetric.grad_norm.toFixed(4)
                      : '—'
                  }
                  hint="Global L2 norm before clipping"
                />
              </div>
            </div>
          </div>

          <div className="grid gap-4 xl:grid-cols-[1.15fr_0.85fr]">
            <div className="panel p-4 sm:p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-[13px] font-medium text-ink">Training and validation loss</h2>
                <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
                  worker-reported metrics only
                </span>
              </div>
              <p className="mt-1 text-[12px] leading-5 text-muted">
                Points appear after each real training step and validation pass. Validation runs
                under <span className="font-mono text-[11px]">torch.no_grad</span> and never updates
                model weights.
              </p>
              <div className="mt-4">
                {detailLoading && !metrics ? (
                  <Skeleton className="h-[220px] w-full" />
                ) : metricsError ? (
                  <Alert variant="error">{metricsError}</Alert>
                ) : (
                  <LossChart metrics={metrics?.items ?? []} />
                )}
              </div>

              <div className="mt-5">
                <div className="flex items-baseline justify-between gap-2">
                  <h3 className="text-[12.5px] font-medium text-ink">Metric history</h3>
                  <span className="font-mono text-[10px] text-faint">
                    {metrics ? `${metrics.items.length} of ${metrics.total} records` : '—'}
                  </span>
                </div>
                {recentMetrics.length === 0 ? (
                  <p className="mt-2 rounded-md border border-dashed border-line px-3 py-4 text-[12px] leading-5 text-faint">
                    No metrics yet. The worker records train metrics at the logging interval and
                    validation metrics at the validation interval.
                  </p>
                ) : (
                  <div className="mt-2 max-h-[300px] overflow-auto rounded-md border border-line">
                    <table className="w-full min-w-[680px] border-collapse text-left">
                      <caption className="sr-only">Training and validation metrics history</caption>
                      <thead className="sticky top-0 bg-canvas">
                        <tr className="border-b border-line font-mono text-[9.5px] uppercase tracking-[0.08em] text-faint">
                          <th scope="col" className="px-3 py-2 font-medium">Kind</th>
                          <th scope="col" className="px-3 py-2 font-medium">Step</th>
                          <th scope="col" className="px-3 py-2 font-medium">Epoch</th>
                          <th scope="col" className="px-3 py-2 font-medium">Loss</th>
                          <th scope="col" className="px-3 py-2 font-medium">LR</th>
                          <th scope="col" className="px-3 py-2 font-medium">Grad norm</th>
                          <th scope="col" className="px-3 py-2 font-medium">Tokens</th>
                          <th scope="col" className="px-3 py-2 font-medium">Tok/s</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line font-mono text-[10.5px] text-muted">
                        {recentMetrics.map((metric) => (
                          <tr key={metric.id}>
                            <td className="px-3 py-1.5">
                              <Badge tone={metric.kind === 'train' ? 'accent' : 'success'}>
                                {metric.kind}
                              </Badge>
                            </td>
                            <td className="px-3 py-1.5">{metric.step}</td>
                            <td className="px-3 py-1.5">{metric.epoch}</td>
                            <td className="px-3 py-1.5 text-subtle">{metric.loss.toFixed(5)}</td>
                            <td className="px-3 py-1.5">
                              {metric.learning_rate === null ? '—' : metric.learning_rate.toExponential(3)}
                            </td>
                            <td className="px-3 py-1.5">
                              {metric.grad_norm === null ? '—' : metric.grad_norm.toFixed(4)}
                            </td>
                            <td className="px-3 py-1.5">{formatNumber(metric.tokens_processed)}</td>
                            <td className="px-3 py-1.5">
                              {metric.tokens_per_second === null
                                ? '—'
                                : formatNumber(Math.round(metric.tokens_per_second))}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            <div className="space-y-4">
              <div className="panel p-4 sm:p-5">
                <h2 className="text-[13px] font-medium text-ink">Execution identity and error inspection</h2>
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[11.5px] leading-4">
                  <div>
                    <dt className="text-faint">Requested device</dt>
                    <dd className="mt-0.5 font-mono text-subtle">{selectedJob.requested_device}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Assigned device</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selectedJob.assigned_device ?? 'Not assigned'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Device used</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selectedJob.device_used ?? 'Not executed'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Precision used</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selectedJob.precision_used
                        ? (PRECISION_LABELS[selectedJob.precision_used] ?? selectedJob.precision_used)
                        : 'Not executed'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">CPU fallback</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selectedJob.cpu_fallback_used ? 'Used (visible)' : 'No'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Optimizer / schedule</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selectedJob.optimizer} / {selectedJob.lr_schedule}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Pipeline run</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">
                      {selectedJob.pipeline_run_id}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Tokenizer</dt>
                    <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                      {selectedJob.tokenizer_id}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Assigned worker</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">
                      {selectedJob.assigned_worker_id ?? 'Not assigned'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Priority</dt>
                    <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                      {selectedJob.priority}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Lease owner</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">
                      {selectedJob.lease_owner ?? '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Heartbeat</dt>
                    <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                      {selectedJob.heartbeat_at ? formatDateTime(selectedJob.heartbeat_at) : '—'}
                    </dd>
                  </div>
                </dl>

                <div className="mt-4 border-t border-line pt-3.5">
                  <h3 className="text-[12.5px] font-medium text-ink">Errors</h3>
                  {errorCode || errorMessageText || errorDetails ? (
                    <div className="mt-2 space-y-2">
                      {errorCode ? (
                        <p className="break-all font-mono text-[11px] text-danger-bright">{errorCode}</p>
                      ) : null}
                      {errorMessageText ? (
                        <p className="text-[12px] leading-5 text-subtle">{errorMessageText}</p>
                      ) : null}
                      {errorDetails ? (
                        <pre className="max-h-[180px] overflow-auto rounded-md border border-line bg-canvas px-3 py-2 font-mono text-[10.5px] leading-4 text-muted">
                          {JSON.stringify(errorDetails, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-1.5 text-[12px] leading-5 text-muted">
                      No execution errors recorded for this job.
                    </p>
                  )}
                </div>
              </div>

              <Alert variant="info">
                <p className="font-medium">M5 checkpoint safety</p>
                <p className="mt-1">
                  Every durable checkpoint is staged, checksummed, verified, manifest-checked, and
                  atomically finalized. Existing checkpoints are never overwritten. Full resume
                  requires matching architecture, tokenizer, dataset artifact, strategy, precision,
                  device, and training configuration; weights-only loads restart from step 0 and do
                  not restore optimizer, scheduler, RNG, dataset cursor, or progress.
                </p>
              </Alert>
            </div>
          </div>

          <LiveTrainingPanel job={selectedJob} />

          <CheckpointPanel
            job={selectedJob}
            checkpoints={checkpoints}
            total={checkpointTotal}
            loading={checkpointsLoading}
            error={checkpointsError}
            storage={checkpointStorage}
            selected={checkpointDetail}
            detailLoading={checkpointDetailLoading}
            busy={checkpointBusy}
            onInspect={(cp) => void handleInspectCheckpoint(cp)}
            onVerify={(cp) => void handleVerifyCheckpoint(cp)}
            onTogglePin={(cp) => void handlePinCheckpoint(cp)}
            onDelete={(cp) => setDeleteCheckpointTarget(cp)}
            onResume={(cp, mode) => setResumeCheckpointTarget({ checkpoint: cp, mode })}
            onRequestManual={(type) => void handleRequestManual(type)}
          />

          <ConfigSnapshot config={config} job={selectedJob} />
        </section>
      ) : null}

      <TrainingJobModal
        open={modalOpen}
        capabilities={capabilities}
        serverError={createError}
        serverFields={createFields}
        pending={creating}
        onClose={() => {
          if (!creating) setModalOpen(false);
        }}
        onSubmit={(payload) => void handleCreate(payload)}
      />

      <ConfirmDialog
        open={cancelTarget !== null}
        title="Cancel training job?"
        description={
          cancelTarget
            ? cancelTarget.status === 'queued'
              ? 'This queued job has not started. Cancelling finalizes it immediately.'
              : 'The worker will request cancellation and stop at the next safe optimizer-step boundary. Any durable checkpoints already saved remain intact and can be verified or resumed explicitly; the job never continues on its own.'
            : ''
        }
        confirmLabel="Cancel job"
        variant="danger"
        onConfirm={handleConfirmCancel}
        onClose={() => {
          if (!cancelBusy) setCancelTarget(null);
        }}
      />

      <ConfirmDialog
        open={deleteCheckpointTarget !== null}
        title="Delete checkpoint?"
        description={
          deleteCheckpointTarget
            ? `Delete ${deleteCheckpointTarget.checkpoint_type === 'full' ? 'full' : 'weights-only'} checkpoint at step ${deleteCheckpointTarget.step} (${formatBytes(deleteCheckpointTarget.size_bytes)})? This removes its metadata and unreferenced artifact. Pinned and in-use checkpoints are refused by the API. The only valid resumable checkpoint is protected from automatic retention, but explicit deletion with confirmation is allowed when it is not pinned or in use.`
            : ''
        }
        confirmLabel="Delete checkpoint"
        variant="danger"
        onConfirm={handleConfirmDeleteCheckpoint}
        onClose={() => {
          if (checkpointBusy?.kind !== 'delete') setDeleteCheckpointTarget(null);
        }}
      />

      <ConfirmDialog
        open={resumeCheckpointTarget !== null}
        title={
          resumeCheckpointTarget?.mode === 'weights_only'
            ? 'Load model weights only?'
            : 'Resume training from checkpoint?'
        }
        description={
          resumeCheckpointTarget
            ? resumeCheckpointTarget.mode === 'full'
              ? `Create a new queued job from full checkpoint step ${resumeCheckpointTarget.checkpoint.step}? Genesis validates architecture, tokenizer, dataset artifact, strategy, precision, device, and configuration, then restores model, optimizer, scheduler, scaler, RNG states, dataset cursor, and progress at that safe boundary. Nothing runs until you press Start training.`
              : `Create a new queued training job from step 0 using only the model weights from checkpoint step ${resumeCheckpointTarget.checkpoint.step}? Optimizer, scheduler, RNG, dataset cursor, and training progress are not restored. Weights-only loading never claims to resume training.`
            : ''
        }
        confirmLabel={resumeCheckpointTarget?.mode === 'weights_only' ? 'Load weights' : 'Resume training'}
        variant="primary"
        onConfirm={handleConfirmResumeCheckpoint}
        onClose={() => {
          if (checkpointBusy?.kind !== 'resume' && checkpointBusy?.kind !== 'weights') {
            setResumeCheckpointTarget(null);
          }
        }}
      />
    </div>
  );
}
