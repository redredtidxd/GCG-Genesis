import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Check,
  Clock,
  Copy,
  Download,
  KeyRound,
  Laptop,
  Plus,
  RefreshCw,
  Server,
  ShieldOff,
  Trash2,
  Wifi,
  WifiOff,
} from 'lucide-react';

import { AddWorkerWizard } from '@/components/workers/AddWorkerWizard';
import { AgentDownloadPanel } from '@/components/workers/AgentDownloadPanel';
import { CompatibilityPanel } from '@/components/workers/CompatibilityPanel';
import { RemoteJobsPanel } from '@/components/workers/RemoteJobsPanel';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, workersApi, type WorkerJobSummary } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type {
  WorkerEnvironment,
  WorkerEvent,
  WorkerResponse,
  WorkerStatus,
} from '@/lib/types';

const STATUS_TONES: Record<WorkerStatus, 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline'> = {
  pending: 'outline',
  online: 'success',
  offline: 'neutral',
  disabled: 'warning',
  draining: 'warning',
  revoked: 'danger',
};

const ENVIRONMENT_LABELS: Record<WorkerEnvironment, string> = {
  local: 'Local computer',
  remote: 'Remote computer',
  server: 'Server computer',
  external: 'External computer',
};

interface IssuedPairingCode {
  workerId: string;
  workerName: string;
  code: string;
  expiresAt: string;
}

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return `${caught.message} (${caught.code})`;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function formatUtil(value: unknown, suffix: string): string {
  if (value === null || value === undefined) return 'Unavailable';
  if (typeof value === 'number' && Number.isFinite(value)) {
    return `${formatNumber(Math.round(value * 100) / 100)}${suffix}`;
  }
  return `${String(value)}${suffix}`;
}

function formatMb(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Not reported';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB`;
  return `${formatNumber(value)} MB`;
}

export default function WorkersPage() {
  const { push } = useToast();
  const pushToast = (title: string, kind: 'success' | 'error' | 'info' = 'info') => push({ kind, title });
  const [workers, setWorkers] = useState<WorkerResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<WorkerResponse | null>(null);
  const [events, setEvents] = useState<WorkerEvent[]>([]);
  const [jobs, setJobs] = useState<WorkerJobSummary[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [pairingCode, setPairingCode] = useState<IssuedPairingCode | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const [removeTarget, setRemoveTarget] = useState<WorkerResponse | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<WorkerResponse | null>(null);
  const [tick, setTick] = useState(0);
  const downloadRef = useRef<HTMLDivElement>(null);

  const loadList = useCallback(async (signal?: AbortSignal, quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const data = await workersApi.list({ limit: 100, signal });
      setWorkers(data.items);
      setTotal(data.total);
      setError(null);
      setSelectedId((current) => {
        if (current && data.items.some((item) => item.id === current)) return current;
        return data.items[0]?.id ?? null;
      });
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setError(friendly(caught, 'Could not load workers.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadList(controller.signal);
    const timer = window.setInterval(() => void loadList(undefined, true), 5000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [loadList, tick]);

  useEffect(() => {
    if (!selectedId) {
      setSelected(null);
      setEvents([]);
      setJobs([]);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setDetailLoading(true);
    Promise.all([
      workersApi.get(selectedId, controller.signal),
      workersApi.events(selectedId, { limit: 50, signal: controller.signal }),
      workersApi.jobs(selectedId, controller.signal),
    ])
      .then(([worker, eventPage, jobPage]) => {
        if (!active) return;
        setSelected(worker);
        setEvents(eventPage.items);
        setJobs(jobPage.items);
      })
      .catch((caught) => {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) return;
        pushToast(friendly(caught, 'Could not load worker details.'), 'error');
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [selectedId, tick, loadList, pushToast]);

  const refresh = () => setTick((value) => value + 1);

  const runAction = async (key: string, work: () => Promise<unknown>, success: string) => {
    setActionBusy(key);
    try {
      await work();
      pushToast(success, 'success');
      refresh();
    } catch (caught) {
      pushToast(friendly(caught, 'Worker action failed.'), 'error');
    } finally {
      setActionBusy(null);
    }
  };

  const issuePairingCode = async (worker: WorkerResponse) => {
    setActionBusy('pairing');
    try {
      const response = await workersApi.pairingCode(worker.id);
      setPairingCode({
        workerId: worker.id,
        workerName: worker.display_name,
        code: response.enrollment_token,
        expiresAt: response.enrollment_expires_at,
      });
      setCopiedCode(false);
      pushToast('New single-use pairing code generated. Older codes are invalid.', 'success');
      refresh();
    } catch (caught) {
      pushToast(friendly(caught, 'Could not generate a pairing code.'), 'error');
    } finally {
      setActionBusy(null);
    }
  };

  const copyPairingCode = async () => {
    if (!pairingCode) return;
    try {
      await navigator.clipboard.writeText(pairingCode.code);
      setCopiedCode(true);
      pushToast('Pairing code copied', 'success');
      window.setTimeout(() => setCopiedCode(false), 2000);
    } catch {
      pushToast('Copy failed. Select the code and copy it manually.', 'error');
    }
  };

  const scrollToDownload = () => {
    downloadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const selectedUtil = (selected?.resource_utilization ?? null) as Record<string, unknown> | null;
  const gpuUtilRaw = selectedUtil?.gpus;
  const gpuUtil = Array.isArray(gpuUtilRaw)
    ? (gpuUtilRaw as Array<Record<string, unknown>>)
    : [];

  const canIssuePairingCode = Boolean(
    selected &&
      selected.status !== 'revoked' &&
      selected.enabled &&
      !(selected.status === 'online' && selected.heartbeat_fresh),
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operate - Genesis Compute Agent"
        title="Workers"
        description="Connect your own computers with Genesis Compute Agent, verify their real hardware, check training compatibility, and send owner-authorized isolated jobs. Nothing runs automatically."
        actions={
          <>
            <Button variant="secondary" onClick={scrollToDownload}>
              <Download size={14} aria-hidden="true" />
              Download agent
            </Button>
            <Button variant="secondary" onClick={refresh} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setWizardOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              Add Worker
            </Button>
          </>
        }
      />

      <section className="panel p-4 sm:p-5" aria-labelledby="connect-computer-heading">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="max-w-3xl">
            <p className="eyebrow">Connect a computer</p>
            <h2 id="connect-computer-heading" className="mt-1 text-[15px] font-semibold tracking-[-0.01em] text-ink">
              Connect an External Computer
            </h2>
            <p className="mt-1.5 text-[12px] leading-5 text-muted">
              Turn another computer you own into a Genesis Worker without installing the full Genesis
              application on it. You install the small standalone Compute Agent there, pair it with a
              temporary single-use code generated here, and choose which bounded jobs it may run.
              The agent shares only the hardware and runtime details shown on this page and activity
              for jobs you explicitly send from your workspace.
            </p>
            <ol className="mt-3 grid gap-2 text-[12px] leading-5 text-muted sm:grid-cols-3">
              <li className="rounded-md border border-line bg-canvas px-3 py-2.5">
                <span className="font-mono text-[10px] text-accent-bright">01</span>
                <p className="mt-0.5 font-medium text-ink">Create the worker</p>
                <p className="mt-0.5 text-[11.5px] text-faint">
                  Choose a name, optional description, type, and tags.
                </p>
              </li>
              <li className="rounded-md border border-line bg-canvas px-3 py-2.5">
                <span className="font-mono text-[10px] text-accent-bright">02</span>
                <p className="mt-0.5 font-medium text-ink">Download and pair</p>
                <p className="mt-0.5 text-[11.5px] text-faint">
                  Install the official agent there and enter your Genesis URL plus the one-time code.
                </p>
              </li>
              <li className="rounded-md border border-line bg-canvas px-3 py-2.5">
                <span className="font-mono text-[10px] text-accent-bright">03</span>
                <p className="mt-0.5 font-medium text-ink">Verify and use</p>
                <p className="mt-0.5 text-[11.5px] text-faint">
                  Confirm CPU, RAM, GPU, driver, CUDA, and PyTorch before sending isolated jobs.
                </p>
              </li>
            </ol>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2 lg:flex-col">
            <Button onClick={() => setWizardOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              Add Worker
            </Button>
            <Button variant="secondary" onClick={scrollToDownload}>
              <Download size={14} aria-hidden="true" />
              Download Official Agent
            </Button>
          </div>
        </div>
      </section>

      {pairingCode ? (
        <Alert variant="warning">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-medium">
                New single-use pairing code for &quot;{pairingCode.workerName}&quot;
              </p>
              <code className="mt-1.5 block break-all font-mono text-[13px] font-semibold text-warning-bright">
                {pairingCode.code}
              </code>
              <p className="mt-1.5 text-[11.5px] leading-4">
                Shown once and expires {formatDateTime(pairingCode.expiresAt)}. Enter it only in
                Genesis Compute Agent on the other computer (Workers agent). Do not use a GPU
                Watcher code here: those codes only work with the GPU Watcher agent. Generating
                another code or pairing consumes it.
              </p>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button size="sm" variant="secondary" onClick={() => void copyPairingCode()}>
                {copiedCode ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                {copiedCode ? 'Copied' : 'Copy'}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setPairingCode(null)}>
                Hide
              </Button>
            </div>
          </div>
        </Alert>
      ) : null}

      {error ? <Alert variant="error">{error}</Alert> : null}

      <section className="panel overflow-hidden" aria-label="Registered workers">
        {loading && workers.length === 0 ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : workers.length === 0 ? (
          <EmptyState
            icon={Server}
            title="No workers registered"
            description="Add a worker to pair a computer with Genesis Compute Agent. Pairing uses a temporary single-use code; the agent then reports real hardware and waits for jobs you authorize."
            action={
              <Button onClick={() => setWizardOpen(true)}>
                <Plus size={15} aria-hidden="true" />
                Add Worker
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1080px] border-collapse text-left">
              <caption className="sr-only">Owner-scoped registered workers</caption>
              <thead>
                <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Worker</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Connection</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Hardware</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">GPU / runtime</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Available</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Current task</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Last heartbeat</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {workers.map((worker) => {
                  const active = worker.id === selectedId;
                  return (
                    <tr
                      key={worker.id}
                      className={active ? 'cursor-pointer bg-raised/70' : 'cursor-pointer transition-colors hover:bg-raised/35'}
                      onClick={() => setSelectedId(worker.id)}
                    >
                      <td className="px-4 py-3 sm:px-5">
                        <button
                          type="button"
                          onClick={() => setSelectedId(worker.id)}
                          className="block max-w-[240px] truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright"
                        >
                          {worker.display_name}
                        </button>
                        <p className="mt-0.5 font-mono text-[10.5px] text-faint">
                          {worker.name} - {ENVIRONMENT_LABELS[worker.environment] ?? worker.environment}
                        </p>
                        {worker.description ? (
                          <p className="mt-1 max-w-[260px] truncate text-[11px] text-muted">{worker.description}</p>
                        ) : null}
                        {worker.tags.length > 0 ? (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {worker.tags.slice(0, 4).map((tag) => (
                              <Badge key={tag} tone="outline">
                                {tag}
                              </Badge>
                            ))}
                            {worker.tags.length > 4 ? (
                              <span className="text-[10px] text-faint">+{worker.tags.length - 4}</span>
                            ) : null}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={STATUS_TONES[worker.status]} dot>
                            {worker.connection_status}
                          </Badge>
                          {worker.maintenance_mode ? <Badge tone="warning">maintenance</Badge> : null}
                          {worker.status === 'pending' && worker.enrollment_expires_at ? (
                            <span className="inline-flex items-center gap-1 font-mono text-[10px] text-faint">
                              <Clock size={10} aria-hidden="true" />
                              code expires {formatDateTime(worker.enrollment_expires_at)}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-3 py-3 text-[11.5px] text-subtle">
                        <p>
                          {worker.hardware.cpu_count ?? '-'} threads - {formatMb(worker.hardware.ram_total_mb)} RAM
                        </p>
                        <p className="mt-0.5 truncate text-faint">
                          {worker.hardware.cpu_model ?? 'CPU not reported yet'}
                        </p>
                      </td>
                      <td className="px-3 py-3 text-[11.5px] text-subtle">
                        <p>
                          {worker.hardware.gpus.length} GPU detected -{' '}
                          {worker.hardware.cuda_available ? 'CUDA verified' : 'CUDA not verified'}
                        </p>
                        <p className="mt-0.5 truncate text-faint">
                          {worker.hardware.gpus[0]
                            ? `${worker.hardware.gpus[0].name} - ${formatMb(worker.hardware.gpus[0].memory_total_mb)}`
                            : worker.hardware.torch_installed
                              ? `PyTorch ${worker.hardware.torch_version ?? ''}`
                              : 'CPU-only / runtime not reported'}
                        </p>
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        <p>{worker.available_resources.cpu_cores ?? '-'} cores</p>
                        <p>{formatMb(worker.available_resources.ram_mb)}</p>
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        {worker.current_job_id ? worker.current_job_id.slice(0, 8) : '-'}
                        {worker.current_task_kind ? (
                          <p className="text-[10px] text-faint">{worker.current_task_kind}</p>
                        ) : null}
                      </td>
                      <td className="px-3 py-3 font-mono text-[10.5px] text-faint">
                        {worker.last_heartbeat_at ? formatDateTime(worker.last_heartbeat_at) : 'Never'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="border-t border-line px-4 py-2.5 text-[11px] text-faint sm:px-5">
          {total} registered worker{total === 1 ? '' : 's'} - online state requires a fresh heartbeat,
          not detection alone.
        </div>
      </section>

      {selectedId ? (
        <>
          <section className="grid gap-4 lg:grid-cols-[1.15fr_1fr]" aria-label="Worker details">
            <div className="panel p-4 sm:p-5">
              {detailLoading && !selected ? (
                <Skeleton className="h-64 w-full" />
              ) : selected ? (
                <>
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <p className="eyebrow">Worker details</p>
                      <h2 className="mt-1 text-[15px] font-semibold tracking-[-0.01em] text-ink">
                        {selected.display_name}
                      </h2>
                      <p className="mt-1 break-all font-mono text-[10.5px] text-faint">
                        id {selected.id} - version {selected.capabilities.worker_version ?? 'unknown'}
                      </p>
                      {selected.description ? (
                        <p className="mt-2 max-w-xl text-[12px] leading-5 text-muted">{selected.description}</p>
                      ) : null}
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <Badge tone={STATUS_TONES[selected.status]} dot>{selected.status}</Badge>
                        <Badge tone="outline">{ENVIRONMENT_LABELS[selected.environment] ?? selected.environment}</Badge>
                        {selected.enabled ? (
                          <Badge tone="success">enabled</Badge>
                        ) : (
                          <Badge tone="warning">disabled</Badge>
                        )}
                        {selected.heartbeat_fresh ? (
                          <Badge tone="success">fresh heartbeat</Badge>
                        ) : (
                          <Badge tone="warning">stale heartbeat</Badge>
                        )}
                        {selected.tags.map((tag) => (
                          <Badge key={tag} tone="accent">{tag}</Badge>
                        ))}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {selected.status !== 'revoked' ? (
                        selected.enabled ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={actionBusy === 'disable'}
                            onClick={() =>
                              void runAction('disable', () => workersApi.disable(selected.id), 'Worker disabled.')
                            }
                          >
                            Disable
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={actionBusy === 'enable'}
                            onClick={() =>
                              void runAction('enable', () => workersApi.enable(selected.id), 'Worker enabled.')
                            }
                          >
                            Enable
                          </Button>
                        )
                      ) : null}
                      {selected.status !== 'revoked' && !selected.maintenance_mode ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy === 'drain'}
                          onClick={() =>
                            void runAction('drain', () => workersApi.drain(selected.id), 'Worker draining for maintenance.')
                          }
                        >
                          Drain
                        </Button>
                      ) : null}
                      {canIssuePairingCode ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy === 'pairing'}
                          onClick={() => void issuePairingCode(selected)}
                        >
                          <KeyRound size={12} aria-hidden="true" />
                          New pairing code
                        </Button>
                      ) : null}
                      {selected.status !== 'revoked' ? (
                        <Button size="sm" variant="dangerGhost" onClick={() => setRevokeTarget(selected)}>
                          <ShieldOff size={12} aria-hidden="true" />
                          Revoke
                        </Button>
                      ) : null}
                      <Button size="sm" variant="dangerGhost" onClick={() => setRemoveTarget(selected)}>
                        <Trash2 size={12} aria-hidden="true" />
                        Remove
                      </Button>
                    </div>
                  </div>

                  {selected.status === 'pending' ? (
                    <Alert variant="info" className="mt-3">
                      This worker is waiting for its first pairing. Use the single-use pairing code from
                      the Add Worker wizard, or generate a new one with &quot;New pairing code&quot;.
                      {selected.enrollment_expires_at
                        ? ` Current code expires ${formatDateTime(selected.enrollment_expires_at)}.`
                        : ''}
                    </Alert>
                  ) : null}

                  <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[11.5px] leading-4">
                    <div>
                      <dt className="text-faint">Operating system</dt>
                      <dd className="mt-0.5 text-subtle">
                        {selected.hardware.os_name ?? 'Not reported'} {selected.hardware.os_version ?? ''} -{' '}
                        {selected.hardware.architecture ?? 'unknown architecture'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">CPU</dt>
                      <dd className="mt-0.5 break-words text-subtle">
                        {selected.hardware.cpu_model ?? 'Not reported'} - {selected.hardware.cpu_count ?? '-'} logical threads
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">RAM total</dt>
                      <dd className="mt-0.5 font-mono text-subtle">
                        {selected.hardware.ram_total_mb !== null ? `${formatNumber(selected.hardware.ram_total_mb)} MB` : 'Not reported'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">PyTorch / CUDA</dt>
                      <dd className="mt-0.5 text-subtle">
                        {selected.hardware.torch_installed ? selected.hardware.torch_version ?? 'installed' : 'not installed'} -{' '}
                        {selected.hardware.cuda_available
                          ? `CUDA ${selected.hardware.cuda_version ?? ''} verified`
                          : 'CUDA not verified / unavailable'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">Supported architectures</dt>
                      <dd className="mt-0.5 break-words text-subtle">
                        {selected.capabilities.supported_architectures.join(', ') || '-'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">Supported strategies</dt>
                      <dd className="mt-0.5 break-words text-subtle">
                        {selected.capabilities.supported_strategies.join(', ') || '-'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">Precisions</dt>
                      <dd className="mt-0.5 font-mono text-subtle">
                        {selected.capabilities.precisions.join(', ') || '-'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-faint">Heartbeat expires</dt>
                      <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                        {selected.heartbeat_expires_at ? formatDateTime(selected.heartbeat_expires_at) : '-'}
                      </dd>
                    </div>
                  </dl>

                  <div className="mt-4 rounded-md border border-line bg-canvas px-3.5 py-3">
                    <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                      Reported utilization and available resources
                    </p>
                    <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[11.5px] text-subtle sm:grid-cols-3">
                      <span>CPU: {formatUtil(selectedUtil?.cpu_utilization_percent, '%')}</span>
                      <span>RAM used: {formatUtil(selectedUtil?.ram_used_mb, ' MB')}</span>
                      <span>RAM available: {formatUtil(selectedUtil?.ram_available_mb, ' MB')}</span>
                      <span>Disk free: {formatUtil(selectedUtil?.disk_free_mb, ' MB')}</span>
                      <span>Disk total: {formatUtil(selectedUtil?.disk_total_mb, ' MB')}</span>
                      <span>Process: {String(selectedUtil?.process_status ?? 'Unavailable')}</span>
                    </div>
                    {selected.hardware.gpus.length > 0 ? (
                      <div className="mt-3 overflow-x-auto">
                        <table className="w-full min-w-[640px] text-left text-[11px]">
                          <thead>
                            <tr className="border-b border-line font-mono text-[9.5px] uppercase text-faint">
                              <th className="py-1.5 pr-2 font-medium">GPU</th>
                              <th className="py-1.5 pr-2 font-medium">VRAM</th>
                              <th className="py-1.5 pr-2 font-medium">Driver</th>
                              <th className="py-1.5 pr-2 font-medium">CUDA cap.</th>
                              <th className="py-1.5 pr-2 font-medium">Util (reported)</th>
                              <th className="py-1.5 font-medium">Runtime</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {selected.hardware.gpus.map((gpu) => {
                              const runtime = selected.available_resources.gpus.find((item) => item.index === gpu.index);
                              const usage = gpuUtil.find((item) => Number(item.index) === gpu.index);
                              return (
                                <tr key={gpu.index}>
                                  <td className="py-1.5 pr-2 text-subtle">
                                    {gpu.index} - {gpu.name}
                                  </td>
                                  <td className="py-1.5 pr-2 font-mono text-muted">{gpu.memory_total_mb} MB</td>
                                  <td className="py-1.5 pr-2 font-mono text-muted">{gpu.driver_version ?? 'Not reported'}</td>
                                  <td className="py-1.5 pr-2 font-mono text-muted">{gpu.cuda_capability ?? '-'}</td>
                                  <td className="py-1.5 pr-2 font-mono text-muted">
                                    {formatUtil(usage?.utilization_percent, '%')}
                                  </td>
                                  <td className="py-1.5">
                                    <Badge tone={runtime?.runtime_available ? 'success' : 'neutral'}>
                                      {runtime?.runtime_available ? 'available' : 'unavailable'}
                                    </Badge>
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="mt-2 text-[11px] text-faint">
                        No GPU was reported by this worker. GPU detection does not make CUDA available.
                      </p>
                    )}
                  </div>

                  <div className="mt-4">
                    <h3 className="text-[12.5px] font-medium text-ink">Active reservations</h3>
                    {selected.active_reservations.length === 0 ? (
                      <p className="mt-1.5 text-[11.5px] text-faint">No active resource reservations.</p>
                    ) : (
                      <div className="mt-2 overflow-x-auto">
                        <table className="w-full min-w-[520px] text-left text-[11px]">
                          <thead>
                            <tr className="border-b border-line font-mono text-[9.5px] uppercase text-faint">
                              <th className="py-1.5 pr-2 font-medium">Resource</th>
                              <th className="py-1.5 pr-2 font-medium">Units</th>
                              <th className="py-1.5 pr-2 font-medium">Task</th>
                              <th className="py-1.5 pr-2 font-medium">Fence</th>
                              <th className="py-1.5 font-medium">Status</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {selected.active_reservations.map((reservation) => (
                              <tr key={reservation.id}>
                                <td className="py-1.5 pr-2 font-mono text-subtle">{reservation.resource_type}</td>
                                <td className="py-1.5 pr-2 font-mono text-muted">{reservation.units}</td>
                                <td className="py-1.5 pr-2 font-mono text-muted">
                                  {reservation.training_job_id?.slice(0, 8) ?? reservation.evaluation_run_id?.slice(0, 8) ?? '-'}
                                </td>
                                <td className="py-1.5 pr-2 font-mono text-muted">{reservation.fencing_token}</td>
                                <td className="py-1.5"><Badge tone="accent">{reservation.status}</Badge></td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  <div className="mt-4">
                    <h3 className="text-[12.5px] font-medium text-ink">Assigned training jobs</h3>
                    {jobs.length === 0 ? (
                      <p className="mt-1.5 text-[11.5px] text-faint">No training jobs have been assigned to this worker.</p>
                    ) : (
                      <ul className="mt-2 space-y-1.5">
                        {jobs.map((job) => (
                          <li
                            key={job.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-[11.5px]"
                          >
                            <span className="font-mono text-subtle">
                              {job.id.slice(0, 8)} - {job.strategy} - {job.priority}
                            </span>
                            <span className="font-mono text-muted">step {job.current_step}/{job.max_steps}</span>
                            <Badge
                              tone={
                                job.status === 'completed'
                                  ? 'success'
                                  : job.status === 'failed'
                                    ? 'danger'
                                    : 'outline'
                              }
                            >
                              {job.status}
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              ) : (
                <p className="text-[12px] text-faint">Select a worker to inspect details.</p>
              )}
            </div>

            <div className="space-y-4">
              <div className="panel p-4 sm:p-5">
                <div className="flex items-center gap-2">
                  <Activity size={14} className="text-accent" aria-hidden="true" />
                  <h3 className="text-[13px] font-medium text-ink">Worker event history</h3>
                </div>
                <p className="mt-1 text-[11px] text-faint">
                  Pairing codes issued or consumed, heartbeats going stale, maintenance, revocation,
                  remote jobs, and connection changes.
                </p>
                {events.length === 0 ? (
                  <p className="mt-3 text-[11.5px] text-faint">No events recorded for this worker.</p>
                ) : (
                  <ul className="mt-3 max-h-[520px] space-y-2 overflow-y-auto">
                    {events.map((event) => (
                      <li key={event.id} className="rounded-md border border-line bg-canvas px-3 py-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Badge tone="outline">{event.event_type}</Badge>
                          <span className="font-mono text-[10px] text-faint">{formatDateTime(event.created_at)}</span>
                        </div>
                        <p className="mt-1 text-[11.5px] leading-4 text-subtle">{event.summary}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="panel p-4 sm:p-5">
                <div className="flex items-center gap-2">
                  {selected?.status === 'online' && selected.heartbeat_fresh ? (
                    <Wifi size={14} className="text-success-bright" aria-hidden="true" />
                  ) : (
                    <WifiOff size={14} className="text-faint" aria-hidden="true" />
                  )}
                  <h3 className="text-[13px] font-medium text-ink">Connection controls</h3>
                </div>
                <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
                  Disconnect the agent itself on the other computer to pause contribution. From here
                  you can disable a worker to stop new work, drain it so active jobs finish, revoke
                  it to invalidate all credentials, or generate a new single-use pairing code for an
                  offline or pending worker. No permanent token is displayed in Genesis.
                </p>
                {selected?.status === 'revoked' ? (
                  <Alert variant="error" className="mt-3">
                    This worker is revoked. Its credentials are invalid and pairing codes are refused.
                    Remove it or create a new worker to reconnect that computer.
                  </Alert>
                ) : null}
              </div>
            </div>
          </section>

          {selected ? (
            <section className="panel p-4 sm:p-5" aria-label="Remote agent jobs">
              <div className="flex items-center gap-2">
                <Laptop size={15} className="text-accent" aria-hidden="true" />
                <h2 className="text-[14px] font-semibold text-ink">Remote agent jobs</h2>
              </div>
              <p className="mt-1 max-w-3xl text-[12px] leading-5 text-muted">
                Send a bounded, owner-authorized job to {selected.display_name}. The agent executes
                only allowlisted operations inside a dedicated isolated workspace with resource and
                time limits, reports progress, and returns a validated result. You can cancel a queued
                job or request cancellation of a running one.
              </p>
              <div className="mt-4">
                <RemoteJobsPanel worker={selected} />
              </div>
            </section>
          ) : null}
        </>
      ) : null}

      <CompatibilityPanel refreshKey={tick} onSelectWorker={(workerId) => setSelectedId(workerId)} />

      <div ref={downloadRef} id="agent-download" className="scroll-mt-4">
        <AgentDownloadPanel />
      </div>

      <AddWorkerWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onChanged={(workerId) => {
          if (workerId) setSelectedId(workerId);
          refresh();
        }}
        onOpenDownload={scrollToDownload}
      />

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke worker?"
        description={
          revokeTarget
            ? `Revoke "${revokeTarget.display_name}" and invalidate all of its credentials? Queued jobs assigned to it return to the queue. Pairing codes will be refused until you create a new worker.`
            : ''
        }
        confirmLabel="Revoke worker"
        variant="danger"
        onClose={() => setRevokeTarget(null)}
        onConfirm={async () => {
          if (!revokeTarget) return;
          const target = revokeTarget;
          await runAction('revoke', () => workersApi.revoke(target.id), 'Worker revoked.');
          setRevokeTarget(null);
        }}
      />

      <ConfirmDialog
        open={removeTarget !== null}
        title="Remove worker?"
        description={
          removeTarget
            ? `Remove "${removeTarget.display_name}" from the registry? Workers with active jobs cannot be removed.`
            : ''
        }
        confirmLabel="Remove worker"
        variant="danger"
        onClose={() => setRemoveTarget(null)}
        onConfirm={async () => {
          if (!removeTarget) return;
          const target = removeTarget;
          await runAction('remove', () => workersApi.remove(target.id), 'Worker removed.');
          setRemoveTarget(null);
          setSelectedId(null);
        }}
      />
    </div>
  );
}
