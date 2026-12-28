import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Ban,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  KeyRound,
  Plus,
  Server,
  RefreshCw,
  XCircle,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Field, Input, Select } from '@/components/ui/Field';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { useToast } from '@/context/ToastContext';
import { ApiError, COMPUTE_CHANGED_EVENT, computeApi } from '@/lib/api';
import {
  COLAB_NOTEBOOK_URL,
  COMPUTE_PROVIDER_GROUPS,
  COMPUTE_PROVIDERS,
  NOTEBOOK_DOWNLOAD_URL,
  SCRIPT_DOWNLOAD_URL,
  computeProviderInfo,
  computeProviderLabel,
  gpuWatcherScriptCommand,
} from '@/lib/computeProviders';
import { formatDateTime, formatNumber, formatRelativeDate, pluralize } from '@/lib/format';
import type {
  ComputeEnvironment,
  ComputeEvent,
  ComputeProvider,
  GpuDevice,
  PairingCodeResponse,
  RuntimeStatus,
  WorkloadKind,
} from '@/lib/types';

const WORKLOAD_LABELS: Record<WorkloadKind, string> = {
  idle: 'Idle',
  genesis_job: 'Genesis job',
  external: 'External workload',
  unknown: 'Unknown',
};

const RUNTIME_LABELS: Record<RuntimeStatus, string> = {
  active: 'Active',
  terminated: 'Terminated',
  unknown: 'Unknown',
};

function formatMemoryMb(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Unknown';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB`;
  return `${formatNumber(value)} MB`;
}

function environmentTone(status: ComputeEnvironment['status']) {
  if (status === 'connected') return 'success' as const;
  if (status === 'pending') return 'warning' as const;
  if (status === 'revoked') return 'danger' as const;
  return 'neutral' as const;
}

function environmentLabel(status: ComputeEnvironment['status']): string {
  if (status === 'pending') return 'Pending pairing';
  if (status === 'connected') return 'Connected';
  if (status === 'revoked') return 'Revoked';
  return 'Disconnected';
}

function gpuStatusTone(status: GpuDevice['status']) {
  if (status === 'available') return 'success' as const;
  if (status === 'occupied') return 'warning' as const;
  return 'outline' as const;
}

function gpuStatusLabel(status: GpuDevice['status']): string {
  if (status === 'available') return 'Available';
  if (status === 'occupied') return 'Occupied';
  return 'Unknown';
}

function GpuRow({ gpu }: { gpu: GpuDevice }) {
  return (
    <li className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[12.5px] font-medium text-ink">
            GPU {gpu.device_index} · {gpu.name}
          </p>
          <p className="mt-1 font-mono text-[10.5px] text-faint">
            {gpu.present ? 'Reported present' : 'Not verified / absent'}
            {gpu.memory_total_mb ? ` · ${formatMemoryMb(gpu.memory_total_mb)} total` : ''}
          </p>
        </div>
        <Badge tone={gpuStatusTone(gpu.status)} dot>
          {gpuStatusLabel(gpu.status)}
        </Badge>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
        <div>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Free memory</p>
          <p className="mt-0.5 font-mono text-[11.5px] text-subtle">
            {gpu.present && gpu.status !== 'unknown' ? formatMemoryMb(gpu.free_memory_mb) : 'Unknown'}
          </p>
        </div>
        <div>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Utilization</p>
          <p className="mt-0.5 font-mono text-[11.5px] text-subtle">
            {gpu.status === 'unknown' || gpu.utilization_percent === null
              ? 'Unknown'
              : `${gpu.utilization_percent.toFixed(0)}%`}
          </p>
        </div>
        <div>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Last seen</p>
          <p className="mt-0.5 font-mono text-[11.5px] text-subtle">
            {gpu.last_seen_at ? formatRelativeDate(gpu.last_seen_at) : 'Never'}
          </p>
        </div>
      </div>
    </li>
  );
}

function EnvironmentCard({
  env,
  busy,
  onNewCode,
  onRevoke,
}: {
  env: ComputeEnvironment;
  busy: boolean;
  onNewCode: () => void;
  onRevoke: () => void;
}) {
  const eligibleCount = env.eligible_jobs.filter((job) => job.eligible).length;
  return (
    <article className="panel overflow-hidden" aria-label={`Compute environment ${env.name}`}>
      <div className="flex flex-col gap-3 border-b border-line px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="break-words text-[14px] font-medium text-ink">{env.name}</h2>
            <Badge tone={environmentTone(env.status)} dot>
              {environmentLabel(env.status)}
            </Badge>
            <Badge tone="outline">{computeProviderLabel(env.provider)}</Badge>
            {env.workload.kind === 'genesis_job' ? (
              <Badge tone="accent">Workload: {env.workload.job_id ?? 'Genesis job'}</Badge>
            ) : null}
          </div>
          <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[10.5px] text-faint">
            <span>Runtime: {RUNTIME_LABELS[env.runtime_status]}</span>
            <span aria-hidden="true" className="text-line-strong">/</span>
            <span>Workload: {WORKLOAD_LABELS[env.workload.kind]}</span>
            {env.agent_version ? (
              <>
                <span aria-hidden="true" className="text-line-strong">/</span>
                <span>Agent {env.agent_version}</span>
              </>
            ) : null}
          </p>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-faint">
            <Clock size={12} aria-hidden="true" />
            {env.last_heartbeat_at ? (
              <span title={formatDateTime(env.last_heartbeat_at)}>
                Last heartbeat {formatRelativeDate(env.last_heartbeat_at)}
                {env.heartbeat_age_seconds !== null ? ` (${env.heartbeat_age_seconds}s ago)` : ''}
              </span>
            ) : (
              <span>No heartbeat received yet</span>
            )}
            <span aria-hidden="true" className="text-line-strong">/</span>
            <span>Timeout {env.heartbeat_timeout_seconds}s</span>
          </p>
        </div>
        {env.status !== 'revoked' ? (
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" onClick={onNewCode} loading={busy}>
              <KeyRound size={13} aria-hidden="true" />
              New pairing code
            </Button>
            <Button variant="dangerGhost" size="sm" onClick={onRevoke}>
              <Ban size={13} aria-hidden="true" />
              Revoke
            </Button>
          </div>
        ) : (
          <Badge tone="danger">Access revoked</Badge>
        )}
      </div>

      {env.status !== 'connected' ? (
        <div className="border-b border-line px-5 py-3">
          <p className="flex items-start gap-2 text-[11.5px] leading-5 text-faint">
            <AlertTriangle size={14} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
            {env.status === 'pending'
              ? 'Waiting for the official agent to pair with the one-time code. No hardware is verified yet.'
              : env.status === 'revoked'
                ? 'This environment was revoked. Its agent tokens no longer work, and all GPU status is Unknown.'
                : 'Status cannot be verified without fresh heartbeats. GPU hardware is shown as Unknown and never as available.'}
          </p>
        </div>
      ) : null}

      <div className="grid gap-0 lg:grid-cols-2">
        <section className="border-b border-line px-5 py-4 lg:border-b-0 lg:border-r" aria-label="Hardware">
          <h3 className="eyebrow">Hardware · {env.gpus.length} {pluralize(env.gpus.length, 'GPU')}</h3>
          {env.gpus.length === 0 ? (
            <p className="mt-3 text-[12px] leading-5 text-faint">
              {env.status === 'connected'
                ? 'The agent has not reported any GPU hardware in this environment.'
                : 'No GPU has been reported for this environment.'}
            </p>
          ) : (
            <ul className="mt-3 space-y-2.5">
              {env.gpus.map((gpu) => (
                <GpuRow key={gpu.device_index} gpu={gpu} />
              ))}
            </ul>
          )}
        </section>

        <section className="px-5 py-4" aria-label="Pending jobs">
          <div className="flex items-center justify-between gap-3">
            <h3 className="eyebrow">Pending training jobs</h3>
            {env.eligible_jobs.length > 0 ? (
              <Badge tone={eligibleCount > 0 ? 'success' : 'outline'}>
                {eligibleCount} eligible / {env.eligible_jobs.length}
              </Badge>
            ) : null}
          </div>
          {env.eligible_jobs.length === 0 ? (
            <p className="mt-3 text-[12px] leading-5 text-faint">
              No queued training jobs exist. When training jobs can be queued, compatibility is
              inspected here and nothing starts automatically.
            </p>
          ) : (
            <>
              <ul className="mt-3 space-y-2">
                {env.eligible_jobs.map((job) => (
                  <li key={job.job_id} className="rounded-md border border-line bg-canvas px-3.5 py-2.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-[12.5px] font-medium text-ink">{job.title}</p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          {job.project_name}
                          {job.required_memory_mb
                            ? ` · needs ${formatNumber(job.required_memory_mb)} MB`
                            : ''}
                        </p>
                      </div>
                      <Badge tone={job.eligible ? 'success' : 'outline'} dot={job.eligible}>
                        {job.eligible ? 'Eligible' : 'Not eligible'}
                      </Badge>
                    </div>
                    {job.eligible ? (
                      <p className="mt-1.5 flex items-center gap-1.5 text-[11.5px] text-success-bright">
                        <CheckCircle2 size={12} aria-hidden="true" />
                        Compatible GPU{job.compatible_gpu_indexes.length === 1 ? '' : 's'}:{' '}
                        {job.compatible_gpu_indexes.join(', ')}
                      </p>
                    ) : (
                      <ul className="mt-1.5 space-y-1">
                        {job.reasons.map((reason) => (
                          <li key={reason} className="flex items-start gap-1.5 text-[11.5px] leading-4 text-faint">
                            <XCircle size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
                            {reason}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-[11px] leading-4 text-faint">
                Eligibility is informational. Genesis never starts a training job automatically;
                explicit user authorization is required.
              </p>
            </>
          )}
        </section>
      </div>
    </article>
  );
}

function PairingPanel({
  pairing,
  onDismiss,
}: {
  pairing: PairingCodeResponse & { environmentName: string };
  onDismiss: () => void;
}) {
  const { push } = useToast();
  const [copied, setCopied] = useState(false);
  const [commandCopied, setCommandCopied] = useState(false);
  const info = computeProviderInfo(pairing.environment.provider);
  const usesNotebook = Boolean(info.usesNotebook);
  const scriptCommand = gpuWatcherScriptCommand(window.location.origin, pairing.pairing_code);

  const copyCommand = async () => {
    try {
      await navigator.clipboard.writeText(scriptCommand);
      setCommandCopied(true);
      push({ kind: 'success', title: 'Command copied' });
      window.setTimeout(() => setCommandCopied(false), 2000);
    } catch {
      push({
        kind: 'error',
        title: 'Copy failed',
        description: 'Select the command and copy it manually.',
      });
    }
  };

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(pairing.pairing_code);
      setCopied(true);
      push({ kind: 'success', title: 'Pairing code copied' });
    } catch {
      push({
        kind: 'error',
        title: 'Copy failed',
        description: 'Select the code and copy it manually.',
      });
    }
  };

  return (
    <section className="panel border-accent/30 p-5" aria-labelledby="pairing-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">One-time pairing code</p>
          <h2 id="pairing-heading" className="mt-1 text-[15px] font-medium text-ink">
            Connect {pairing.environmentName}
          </h2>
        </div>
        <Button variant="ghost" size="sm" onClick={onDismiss}>
          Dismiss
        </Button>
      </div>
      <div className="mt-4 flex flex-col gap-3 rounded-md border border-line bg-canvas p-3.5 sm:flex-row sm:items-center sm:justify-between">
        <code className="break-all font-mono text-[13px] font-medium text-accent-bright">
          {pairing.pairing_code}
        </code>
        <Button variant="secondary" size="sm" onClick={() => void copyCode()}>
          <Copy size={13} aria-hidden="true" />
          {copied ? 'Copied' : 'Copy code'}
        </Button>
      </div>
      <p className="mt-3 text-[12px] leading-5 text-muted">{pairing.message}</p>
      <p className="mt-2 rounded-md border border-warning/30 bg-warning-soft/20 px-3 py-2 text-[11.5px] leading-5 text-warning-bright">
        This code is only for the GPU Watcher agent. It does not work in Genesis Compute Agent,
        which pairs only with a code from Workers → Add Worker.
      </p>
      <p className="mt-2 text-[11.5px] leading-5 text-faint">
        Expires {formatDateTime(pairing.pairing_expires_at)} ({pairing.pairing_code_ttl_minutes}{' '}
        minutes). Provider: <span className="text-subtle">{info.label}</span>.
      </p>

      <div className="mt-4 rounded-md border border-line bg-canvas p-4">
        <p className="text-[12px] font-medium text-ink">Connect this {info.label} environment</p>
        <p className="mt-1 text-[11.5px] leading-5 text-muted">{info.hint}</p>

        {usesNotebook ? (
          <>
            <ol className="mt-3 space-y-1.5 text-[11.5px] leading-5 text-subtle">
              <li>1. Open the official notebook in your own account (download it first if your provider asks for a notebook file).</li>
              <li>2. Enable a GPU runtime and Internet access for the notebook.</li>
              <li>3. Run the cell and enter the Genesis URL and the pairing code shown above.</li>
              <li>4. Optional: after pairing, choose one dataset version from your Genesis account to download into <code className="font-mono text-[10.5px]">./genesis_dataset/</code>. Drive stays read-only; results are not uploaded back.</li>
            </ol>
            <div className="mt-3 flex flex-wrap gap-2">
              {pairing.environment.provider === 'colab' ? (
                <a
                  href={COLAB_NOTEBOOK_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md bg-accent px-3 text-[12px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  <ExternalLink size={13} aria-hidden="true" />
                  Open in Google Colab
                </a>
              ) : (
                <a
                  href={info.url ?? 'https://www.kaggle.com/code'}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md bg-accent px-3 text-[12px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  <ExternalLink size={13} aria-hidden="true" />
                  Open {info.label}
                </a>
              )}
              <a
                href={NOTEBOOK_DOWNLOAD_URL}
                className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Download size={13} aria-hidden="true" />
                Download notebook (.ipynb)
              </a>
              <a
                href={SCRIPT_DOWNLOAD_URL}
                className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Download size={13} aria-hidden="true" />
                Download agent script
              </a>
            </div>
          </>
        ) : (
          <>
            <p className="mt-3 text-[11.5px] leading-5 text-subtle">
              Run these commands in the GPU server terminal (SSH or web terminal). Python 3.9+ is
              recommended; nvidia-smi is used for GPU details when available.
            </p>
            <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all rounded-md border border-line bg-canvas px-3 py-2.5 font-mono text-[10.5px] leading-4 text-subtle">
              {scriptCommand}
            </pre>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" onClick={() => void copyCommand()}>
                {commandCopied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                {commandCopied ? 'Copied' : 'Copy command'}
              </Button>
              <a
                href={SCRIPT_DOWNLOAD_URL}
                className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Download size={13} aria-hidden="true" />
                Download agent script
              </a>
            </div>
          </>
        )}

        <p className="mt-3 text-[11px] leading-4 text-faint">
          Monitoring only. To run training jobs on a GPU server you rent or own, use Workers →
          Genesis Compute Agent instead.
        </p>
      </div>
    </section>
  );
}

function EventsPanel({ events, names }: { events: ComputeEvent[]; names: Map<string, string> }) {
  return (
    <section className="panel overflow-hidden" aria-labelledby="watcher-events-heading">
      <div className="flex min-h-[46px] items-center justify-between gap-3 border-b border-line px-5 py-2">
        <h2 id="watcher-events-heading" className="text-[13px] font-medium text-ink">
          Watcher events
        </h2>
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
          Latest {events.length}
        </span>
      </div>
      {events.length === 0 ? (
        <p className="px-5 py-5 text-[12px] leading-5 text-faint">
          No watcher events yet. Connection, GPU, runtime, and hardware changes will appear here
          with server timestamps.
        </p>
      ) : (
        <ul className="divide-y divide-line">
          {events.map((event) => (
            <li key={event.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 px-5 py-2.5">
              <div className="min-w-0">
                <p className="text-[12px] leading-5 text-subtle">{event.summary}</p>
                <p className="mt-0.5 font-mono text-[10px] text-faint">
                  {names.get(event.environment_id) ?? 'Environment'}
                  {event.device_index !== null ? ` · GPU ${event.device_index}` : ''}
                </p>
              </div>
              <span
                className="shrink-0 font-mono text-[10px] text-faint"
                title={formatDateTime(event.created_at)}
              >
                {formatRelativeDate(event.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ComputePage() {
  const { push } = useToast();
  const [envs, setEnvs] = useState<ComputeEnvironment[]>([]);
  const [events, setEvents] = useState<ComputeEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState('');
  const [provider, setProvider] = useState<ComputeProvider>('colab');
  const [nameError, setNameError] = useState<string | undefined>();
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [pairing, setPairing] = useState<(PairingCodeResponse & { environmentName: string }) | null>(
    null,
  );
  const [busyId, setBusyId] = useState<string | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<ComputeEnvironment | null>(null);

  const load = useCallback(async (showSpinner = false) => {
    if (showSpinner) setLoading(true);
    try {
      const [environmentResponse, eventResponse] = await Promise.all([
        computeApi.list(),
        computeApi.events({ limit: 30 }),
      ]);
      setEnvs(environmentResponse.items);
      setEvents(eventResponse.items);
      setError(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : 'GPU Watcher data could not be loaded. Try again.',
      );
    } finally {
      if (showSpinner) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(true);
    const timer = window.setInterval(() => void load(false), 15_000);
    const handleChanged = () => void load(false);
    window.addEventListener(COMPUTE_CHANGED_EVENT, handleChanged);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(COMPUTE_CHANGED_EVENT, handleChanged);
    };
  }, [load]);

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setCreateError(null);
    const clean = name.trim();
    if (clean.length < 2 || clean.length > 80) {
      setNameError('Environment name must be 2 to 80 characters.');
      return;
    }
    setNameError(undefined);
    setCreating(true);
    try {
      const response = await computeApi.create({ name: clean, provider });
      setPairing({ ...response, environmentName: response.environment.name });
      setCreateOpen(false);
      setName('');
      setProvider('colab');
      await load(false);
      push({ kind: 'success', title: 'Environment created', description: 'Pairing code issued.' });
    } catch (caught) {
      if (caught instanceof ApiError) {
        if (caught.fields.name) {
          setNameError(caught.fields.name);
        } else {
          setCreateError(caught.message);
        }
      } else {
        setCreateError('The environment could not be created. Try again.');
      }
    } finally {
      setCreating(false);
    }
  };

  const handleNewCode = async (env: ComputeEnvironment) => {
    setBusyId(env.id);
    try {
      const response = await computeApi.issuePairingCode(env.id);
      setPairing({ ...response, environmentName: response.environment.name });
      await load(false);
      push({
        kind: 'success',
        title: 'New pairing code issued',
        description: 'Previous agent tokens for this environment were revoked.',
      });
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not issue a pairing code',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleRevoke = async () => {
    if (!revokeTarget) return;
    const target = revokeTarget;
    try {
      await computeApi.revoke(target.id);
      setRevokeTarget(null);
      push({ kind: 'success', title: 'Environment revoked', description: target.name });
      await load(false);
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not revoke environment',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    }
  };

  const connectedCount = envs.filter((env) => env.status === 'connected').length;
  const availableGpus = envs.reduce(
    (total, env) => total + env.gpus.filter((gpu) => gpu.status === 'available').length,
    0,
  );
  const eligibleJobs = envs.reduce(
    (total, env) => total + env.eligible_jobs.filter((job) => job.eligible).length,
    0,
  );
  const names = new Map(envs.map((env) => [env.id, env.name]));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operate · Compute Connector"
        title="GPU Watcher"
        description="Monitor explicitly authorized compute environments, GPU availability, and runtime status. Status comes only from fresh agent heartbeats; unverifiable state is shown as Unknown or Disconnected."
        actions={
          <>
            <Link
              to="/workers"
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3.5 text-[13px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <Server size={14} aria-hidden="true" />
              Workers &amp; Compute Agent
            </Link>
            <Button variant="secondary" size="md" onClick={() => void load(false)}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              Add environment
            </Button>
          </>
        }
      />

      <ContextHelp
        lessonIds={['gcg-compute-connector', 'google-colab', 'connection-states-and-permissions']}
      />

      <Alert variant="info">
        GPU Watcher is monitoring-only. It never starts training jobs automatically, never logs in
        to Google, and never inspects private account data. Pending jobs marked eligible require
        explicit user authorization before any workload starts. If you connect Google Drive
        (read-only) and import a dataset, the notebook agent can download one dataset version you
        explicitly select into its runtime; it cannot write results back to Drive.
      </Alert>

      {pairing ? <PairingPanel pairing={pairing} onDismiss={() => setPairing(null)} /> : null}

      {createOpen ? (
        <section className="panel max-w-[680px] p-5" aria-labelledby="create-environment-heading">
          <h2 id="create-environment-heading" className="text-[14px] font-medium text-ink">
            Add a compute environment
          </h2>
          <p className="mt-1.5 text-[12px] leading-5 text-muted">
            Choose a notebook (Colab, Kaggle) or any GPU cloud/server you rent. Genesis creates a
            one-time pairing code for the GPU Watcher monitoring agent and shows the exact notebook
            or command on the next step. This is separate from Genesis Compute Agent used in
            Workers to run jobs; the pairing codes are not interchangeable.
          </p>
          <form onSubmit={(event) => void handleCreate(event)} noValidate className="mt-4 space-y-4">
            {createError ? <Alert variant="error">{createError}</Alert> : null}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Environment name" error={nameError}>
                <Input
                  value={name}
                  onChange={(event) => {
                    setName(event.target.value);
                    if (nameError) setNameError(undefined);
                    setCreateError(null);
                  }}
                  placeholder="Colab T4 runtime"
                  maxLength={80}
                  autoComplete="off"
                />
              </Field>
              <Field label="Provider" hint={computeProviderInfo(provider).hint}>
                <Select
                  value={provider}
                  onChange={(event) => setProvider(event.target.value as ComputeProvider)}
                >
                  {COMPUTE_PROVIDER_GROUPS.map((group) => (
                    <optgroup key={group} label={group}>
                      {COMPUTE_PROVIDERS.filter((item) => item.group === group).map((item) => (
                        <option key={item.value} value={item.value}>
                          {item.label}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </Select>
              </Field>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" loading={creating}>
                Create environment
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setCreateOpen(false);
                  setCreateError(null);
                  setNameError(undefined);
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        </section>
      ) : null}

      {loading && envs.length === 0 && !error ? (
        <div className="space-y-4" role="status" aria-label="Loading compute environments">
          <div className="panel p-5">
            <Skeleton className="h-4 w-44" />
            <Skeleton className="mt-3 h-3 w-72" />
            <Skeleton className="mt-5 h-20 w-full" />
          </div>
          <div className="panel p-5">
            <Skeleton className="h-4 w-36" />
            <Skeleton className="mt-3 h-3 w-64" />
          </div>
        </div>
      ) : error && envs.length === 0 ? (
        <ErrorState
          title="GPU Watcher could not be loaded"
          message={error}
          onRetry={() => void load(true)}
        />
      ) : envs.length === 0 ? (
        <section className="panel">
          <EmptyState
            icon={Cpu}
            title="No compute environments"
            description="Add an environment for Google Colab, Kaggle, RunPod, Vast.ai, Lambda, Paperspace, Lightning AI, a rented server, or a custom GPU machine. Genesis gives you the official notebook or exact command plus a one-time GPU Watcher pairing code. It only reports what that authorized agent observes. To run jobs on your own or rented GPU server, use Workers with Genesis Compute Agent instead."
            action={
              <Button size="sm" onClick={() => setCreateOpen(true)}>
                <Plus size={14} aria-hidden="true" />
                Add environment
              </Button>
            }
          />
        </section>
      ) : (
        <>
          <section aria-label="Compute summary" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="panel px-4 py-3">
              <p className="text-[11.5px] font-medium text-muted">Connected environments</p>
              <p className="mt-2 font-mono text-[22px] font-medium leading-none text-ink">
                {connectedCount}
                <span className="text-[12px] text-faint"> / {envs.length}</span>
              </p>
            </div>
            <div className="panel px-4 py-3">
              <p className="text-[11.5px] font-medium text-muted">GPUs available</p>
              <p className="mt-2 font-mono text-[22px] font-medium leading-none text-ink">
                {availableGpus}
              </p>
              <p className="mt-1.5 text-[10.5px] text-faint">Fresh heartbeats, idle and below thresholds</p>
            </div>
            <div className="panel px-4 py-3">
              <p className="text-[11.5px] font-medium text-muted">Eligible pending jobs</p>
              <p className="mt-2 font-mono text-[22px] font-medium leading-none text-ink">
                {eligibleJobs}
              </p>
              <p className="mt-1.5 text-[10.5px] text-faint">Never started automatically</p>
            </div>
            <div className="panel px-4 py-3">
              <p className="text-[11.5px] font-medium text-muted">Latest event</p>
              <p className="mt-2 truncate text-[12.5px] text-subtle">
                {events[0] ? formatRelativeDate(events[0].created_at) : 'No events yet'}
              </p>
              <p className="mt-1.5 truncate text-[10.5px] text-faint">
                {events[0] ? events[0].event_type : 'Waiting for agents'}
              </p>
            </div>
          </section>

          <div className="space-y-4">
            {envs.map((env) => (
              <EnvironmentCard
                key={env.id}
                env={env}
                busy={busyId === env.id}
                onNewCode={() => void handleNewCode(env)}
                onRevoke={() => setRevokeTarget(env)}
              />
            ))}
          </div>

          <EventsPanel events={events} names={names} />
        </>
      )}

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke this compute environment?"
        description={
          revokeTarget
            ? `Revoking ${revokeTarget.name} immediately invalidates its agent tokens and pairing code. Status becomes Revoked and GPUs show Unknown. Historical events and notifications stay.`
            : ''
        }
        confirmLabel="Revoke environment"
        variant="danger"
        onConfirm={handleRevoke}
        onClose={() => setRevokeTarget(null)}
      />
    </div>
  );
}
