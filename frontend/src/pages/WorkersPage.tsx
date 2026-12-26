import { useCallback, useEffect, useState } from 'react';
import {
  Cpu,
  KeyRound,
  Plus,
  RefreshCw,
  Server,
  ShieldOff,
  Trash2,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { Field } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, workersApi, type WorkerJobSummary } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type {
  WorkerEnrollmentResponse,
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
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState({
    name: '',
    display_name: '',
    environment: 'local' as WorkerEnvironment,
  });
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [enrollment, setEnrollment] = useState<WorkerEnrollmentResponse | null>(null);
  const [rotatedToken, setRotatedToken] = useState<{ workerId: string; token: string } | null>(null);
  const [removeTarget, setRemoveTarget] = useState<WorkerResponse | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<WorkerResponse | null>(null);
  const [tick, setTick] = useState(0);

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

  const submitCreate = async () => {
    setFormError(null);
    setCreating(true);
    try {
      const result = await workersApi.create({
        name: form.name.trim(),
        display_name: form.display_name.trim() || form.name.trim(),
        environment: form.environment,
      });
      setEnrollment(result);
      setForm({ name: '', display_name: '', environment: 'local' });
      setModalOpen(false);
      pushToast('Worker registered. Copy its one-time enrollment token now.', 'success');
      refresh();
    } catch (caught) {
      setFormError(friendly(caught, 'Could not register the worker.'));
    } finally {
      setCreating(false);
    }
  };

  const selectedUtil = (selected?.resource_utilization ?? null) as Record<string, unknown> | null;
  const gpuUtilRaw = selectedUtil?.gpus;
  const gpuUtil = Array.isArray(gpuUtilRaw)
    ? (gpuUtilRaw as Array<Record<string, unknown>>)
    : [];

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operate · M6 Worker System"
        title="Workers"
        description="Register independent execution workers, inspect their reported hardware and capabilities, watch real resource usage, and control enrollment, rotation, maintenance, and revocation."
        actions={
          <>
            <Button variant="secondary" onClick={refresh} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setModalOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              Register worker
            </Button>
          </>
        }
      />

      {enrollment ? (
        <Alert variant="success">
          <p className="font-medium">
            Worker “{enrollment.name}” registered · enrollment token (shown once, expires{' '}
            {formatDateTime(enrollment.enrollment_expires_at)})
          </p>
          <pre className="mt-2 overflow-x-auto rounded border border-success/25 bg-canvas px-3 py-2 font-mono text-[10.5px] text-success-bright">
            {enrollment.enrollment_token}
          </pre>
          <p className="mt-2 text-[11.5px] leading-4">
            Start the worker process with this token, then it is hashed and invalidated on first enrollment:
          </p>
          <pre className="mt-1.5 overflow-x-auto rounded border border-line bg-canvas px-3 py-2 font-mono text-[10.5px] text-subtle">
            {`cd backend && uv run python -m app.worker.worker --api-url http://127.0.0.1:8000 --enrollment-token ${enrollment.enrollment_token}`}
          </pre>
          <div className="mt-2">
            <Button size="sm" variant="secondary" onClick={() => setEnrollment(null)}>
              Hide token
            </Button>
          </div>
        </Alert>
      ) : null}

      {rotatedToken ? (
        <Alert variant="warning">
          <p className="font-medium">
            New credential for worker {rotatedToken.workerId.slice(0, 8)} (shown once). Previous tokens are revoked.
          </p>
          <pre className="mt-2 overflow-x-auto rounded border border-warning/25 bg-canvas px-3 py-2 font-mono text-[10.5px] text-warning-bright">
            {rotatedToken.token}
          </pre>
          <div className="mt-2">
            <Button size="sm" variant="secondary" onClick={() => setRotatedToken(null)}>
              Hide credential
            </Button>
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
            description="Workers are independent processes that execute training and evaluation jobs. Register a worker, enroll it with the one-time token, and the scheduler can assign compatible jobs to it."
            action={
              <Button onClick={() => setModalOpen(true)}>
                <Plus size={15} aria-hidden="true" />
                Register worker
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse text-left">
              <caption className="sr-only">Owner-scoped registered workers</caption>
              <thead>
                <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Worker</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Connection</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Hardware</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Capabilities</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Available</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Current job</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Last heartbeat</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {workers.map((worker) => {
                  const active = worker.id === selectedId;
                  return (
                    <tr
                      key={worker.id}
                      className={active ? 'bg-raised/70' : 'cursor-pointer transition-colors hover:bg-raised/35'}
                      onClick={() => setSelectedId(worker.id)}
                    >
                      <td className="px-4 py-3 sm:px-5">
                        <button
                          type="button"
                          onClick={() => setSelectedId(worker.id)}
                          className="block max-w-[220px] truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright"
                        >
                          {worker.display_name}
                        </button>
                        <p className="mt-0.5 font-mono text-[10.5px] text-faint">
                          {worker.name} · {worker.environment} · {worker.id.slice(0, 8)}
                        </p>
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={STATUS_TONES[worker.status]} dot>
                            {worker.connection_status}
                          </Badge>
                          {worker.maintenance_mode ? <Badge tone="warning">maintenance</Badge> : null}
                        </div>
                      </td>
                      <td className="px-3 py-3 text-[11.5px] text-subtle">
                        <p>{worker.hardware.cpu_count ?? '—'} CPU · {worker.hardware.ram_total_mb ?? '—'} MB RAM</p>
                        <p className="mt-0.5 text-faint">
                          {worker.hardware.gpus.length} GPU detected ·{' '}
                          {worker.hardware.cuda_available ? 'CUDA ready' : 'CUDA unavailable'}
                        </p>
                      </td>
                      <td className="px-3 py-3 text-[11.5px] text-subtle">
                        <p>{worker.capabilities.precisions.join(', ') || '—'}</p>
                        <p className="mt-0.5 truncate text-faint">
                          {worker.capabilities.supported_strategies.join(', ') || 'no strategies'}
                        </p>
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        <p>{worker.available_resources.cpu_cores ?? '—'} cores</p>
                        <p>{worker.available_resources.ram_mb ?? '—'} MB</p>
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        {worker.current_job_id ? worker.current_job_id.slice(0, 8) : '—'}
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
          {total} registered worker{total === 1 ? '' : 's'} · online state requires a fresh heartbeat, not detection alone.
        </div>
      </section>

      {selectedId ? (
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
                      id {selected.id} · version {selected.capabilities.worker_version ?? 'unknown'}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <Badge tone={STATUS_TONES[selected.status]} dot>{selected.status}</Badge>
                      <Badge tone="outline">{selected.environment}</Badge>
                      {selected.enabled ? <Badge tone="success">enabled</Badge> : <Badge tone="warning">disabled</Badge>}
                      {selected.heartbeat_fresh ? (
                        <Badge tone="success">fresh heartbeat</Badge>
                      ) : (
                        <Badge tone="warning">stale heartbeat</Badge>
                      )}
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
                    {selected.status !== 'revoked' ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={actionBusy === 'rotate'}
                        onClick={() =>
                          void runAction(
                            'rotate',
                            async () => {
                              const response = await workersApi.rotate(selected.id);
                              setRotatedToken({ workerId: selected.id, token: response.worker_token });
                            },
                            'Credentials rotated. Copy the new token now.',
                          )
                        }
                      >
                        <KeyRound size={12} aria-hidden="true" />
                        Rotate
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

                <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[11.5px] leading-4">
                  <div>
                    <dt className="text-faint">Operating system</dt>
                    <dd className="mt-0.5 text-subtle">
                      {selected.hardware.os_name ?? '—'} {selected.hardware.os_version ?? ''} ·{' '}
                      {selected.hardware.architecture ?? '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">CPU</dt>
                    <dd className="mt-0.5 text-subtle">
                      {selected.hardware.cpu_model ?? '—'} · {selected.hardware.cpu_count ?? '—'} cores
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">RAM total</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selected.hardware.ram_total_mb !== null ? `${selected.hardware.ram_total_mb} MB` : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">PyTorch / CUDA</dt>
                    <dd className="mt-0.5 text-subtle">
                      {selected.hardware.torch_installed ? selected.hardware.torch_version ?? 'installed' : 'not installed'} ·{' '}
                      {selected.hardware.cuda_available
                        ? `CUDA ${selected.hardware.cuda_version ?? ''}`
                        : 'CUDA unavailable'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Supported architectures</dt>
                    <dd className="mt-0.5 break-words text-subtle">
                      {selected.capabilities.supported_architectures.join(', ') || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Supported strategies</dt>
                    <dd className="mt-0.5 break-words text-subtle">
                      {selected.capabilities.supported_strategies.join(', ') || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Precisions</dt>
                    <dd className="mt-0.5 font-mono text-subtle">
                      {selected.capabilities.precisions.join(', ') || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-faint">Heartbeat expires</dt>
                    <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                      {selected.heartbeat_expires_at ? formatDateTime(selected.heartbeat_expires_at) : '—'}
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
                      <table className="w-full min-w-[480px] text-left text-[11px]">
                        <thead>
                          <tr className="border-b border-line font-mono text-[9.5px] uppercase text-faint">
                            <th className="py-1.5 pr-2 font-medium">GPU</th>
                            <th className="py-1.5 pr-2 font-medium">VRAM total</th>
                            <th className="py-1.5 pr-2 font-medium">VRAM free</th>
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
                                  {gpu.index} · {gpu.name}
                                </td>
                                <td className="py-1.5 pr-2 font-mono text-muted">{gpu.memory_total_mb} MB</td>
                                <td className="py-1.5 pr-2 font-mono text-muted">
                                  {runtime ? `${runtime.free_vram_mb} MB` : '—'}
                                </td>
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
                                {reservation.training_job_id?.slice(0, 8) ?? reservation.evaluation_run_id?.slice(0, 8) ?? '—'}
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
                  <h3 className="text-[12.5px] font-medium text-ink">Assigned jobs</h3>
                  {jobs.length === 0 ? (
                    <p className="mt-1.5 text-[11.5px] text-faint">No jobs have been assigned to this worker.</p>
                  ) : (
                    <ul className="mt-2 space-y-1.5">
                      {jobs.map((job) => (
                        <li key={job.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-[11.5px]">
                          <span className="font-mono text-subtle">{job.id.slice(0, 8)} · {job.strategy} · {job.priority}</span>
                          <span className="font-mono text-muted">step {job.current_step}/{job.max_steps}</span>
                          <Badge tone={job.status === 'completed' ? 'success' : job.status === 'failed' ? 'danger' : 'outline'}>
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
                <Cpu size={14} className="text-accent" aria-hidden="true" />
                <h3 className="text-[13px] font-medium text-ink">Worker event history</h3>
              </div>
              <p className="mt-1 text-[11px] text-faint">
                Enrollment, heartbeats going stale, maintenance, rotation, revocation, and connection changes.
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
          </div>
        </section>
      ) : null}

      <Modal
        open={modalOpen}
        onClose={() => {
          if (!creating) setModalOpen(false);
        }}
        title="Register worker"
        description="Registration creates a worker identity and a one-time enrollment token. The token is shown only once."
      >
        <div className="space-y-4">
          {formError ? <Alert variant="error">{formError}</Alert> : null}
          <Field label="Worker name" hint="Lowercase letters, digits, '-' and '_'. Unique in your workspace.">
            <input
              className="control"
              value={form.name}
              onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
              placeholder="cpu-worker-01"
            />
          </Field>
          <Field label="Display name">
            <input
              className="control"
              value={form.display_name}
              onChange={(event) => setForm((current) => ({ ...current, display_name: event.target.value }))}
              placeholder="CPU Worker 01"
            />
          </Field>
          <Field label="Environment" hint="Describes where the worker runs. Remote workers need shared database and artifact storage.">
            <select
              className="control"
              value={form.environment}
              onChange={(event) =>
                setForm((current) => ({ ...current, environment: event.target.value as WorkerEnvironment }))
              }
            >
              <option value="local">Local</option>
              <option value="remote">Remote</option>
              <option value="server">Server</option>
              <option value="external">External provider</option>
            </select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={creating}>
              Cancel
            </Button>
            <Button onClick={() => void submitCreate()} loading={creating} disabled={form.name.trim().length < 2}>
              Register worker
            </Button>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke worker?"
        description={
          revokeTarget
            ? `Revoke “${revokeTarget.display_name}” and invalidate all of its credentials? Queued jobs assigned to it return to the queue.`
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
            ? `Remove “${removeTarget.display_name}” from the registry? Workers with active jobs cannot be removed.`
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
