import { useCallback, useEffect, useState } from 'react';
import { ListFilter, Play, RefreshCw, XCircle, CheckCircle2 } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, workersApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { SchedulerJob, SchedulerQueueResponse, WorkerEvaluation } from '@/lib/types';

const PRIORITY_TONES: Record<string, 'neutral' | 'accent' | 'warning' | 'outline'> = {
  high: 'warning',
  normal: 'accent',
  low: 'outline',
};

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return `${caught.message} (${caught.code})`;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function WorkerDecisionList({ workers, kind }: { workers: WorkerEvaluation[]; kind: 'eligible' | 'rejected' }) {
  if (workers.length === 0) {
    return (
      <p className="text-[11px] text-faint">
        {kind === 'eligible' ? 'No eligible worker.' : 'No rejected worker.'}
      </p>
    );
  }
  return (
    <ul className="space-y-1.5">
      {workers.map((worker) => (
        <li
          key={worker.worker_id}
          className="rounded-md border border-line bg-canvas px-2.5 py-2 text-[11px] leading-4"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {kind === 'eligible' ? (
              <CheckCircle2 size={12} className="text-success-bright" aria-hidden="true" />
            ) : (
              <XCircle size={12} className="text-danger-bright" aria-hidden="true" />
            )}
            <span className="font-medium text-subtle">{worker.name}</span>
            <span className="font-mono text-[10px] text-faint">
              {worker.active_jobs} active · {worker.free_cpu_cores ?? '—'} CPU free · {worker.free_ram_mb ?? '—'} MB free
            </span>
          </div>
          <p className="mt-1 text-muted">{worker.reasons.join(' ')}</p>
        </li>
      ))}
    </ul>
  );
}

function Requirements({ job }: { job: SchedulerJob }) {
  const reqs = job.resource_requirements ?? {};
  const entries: Array<[string, unknown]> = [
    ['CPU cores', reqs.cpu_cores],
    ['RAM MB', reqs.ram_mb],
    ['GPU required', reqs.gpu_required],
    ['GPU count', reqs.gpu_count],
    ['VRAM MB', reqs.vram_mb],
    ['Exclusive GPU', reqs.exclusive_gpu],
    ['Precision', reqs.precision],
    ['Requested device', reqs.requested_device],
    ['Architecture', reqs.architecture],
  ];
  return (
    <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] sm:grid-cols-3">
      {entries.map(([label, value]) => (
        <div key={label}>
          <dt className="text-faint">{label}</dt>
          <dd className="mt-0.5 break-words font-mono text-subtle">
            {value === null || value === undefined ? '—' : String(value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export default function SchedulerPage() {
  const { push } = useToast();
  const [queue, setQueue] = useState<SchedulerQueueResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal, quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const data = await workersApi.schedulerQueue(signal);
      setQueue(data);
      setError(null);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setError(friendly(caught, 'Could not load the scheduler queue.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => void load(undefined, true), 4000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load]);

  const runScheduler = async () => {
    setRunning(true);
    try {
      const result = await workersApi.runScheduler();
      setQueue(result.queue);
      push({
        kind: 'success',
        title: `Scheduler pass complete: ${result.assigned_jobs} job${result.assigned_jobs === 1 ? '' : 's'} assigned.`,
      });
      setError(null);
    } catch (caught) {
      push({ kind: 'error', title: friendly(caught, 'Scheduler pass failed.') });
    } finally {
      setRunning(false);
    }
  };

  const policy = queue?.policy ?? {};
  const items = queue?.items ?? [];

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operate · M6 Scheduler"
        title="Scheduler"
        description="See how queued and active training jobs map to registered workers. Every assignment and rejection records its reason from real reported capabilities and active reservations."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => void runScheduler()} loading={running}>
              <Play size={13} aria-hidden="true" />
              Run scheduler pass
            </Button>
          </>
        }
      />

      {error ? <Alert variant="error">{error}</Alert> : null}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Scheduler policy summary">
        <div className="panel p-4">
          <p className="eyebrow">Online workers</p>
          <p className="mt-1.5 font-mono text-[22px] font-medium text-ink">{queue?.online_workers ?? '—'}</p>
          <p className="mt-1 text-[11px] text-faint">Enabled, not draining, fresh heartbeat</p>
        </div>
        <div className="panel p-4">
          <p className="eyebrow">Queue jobs</p>
          <p className="mt-1.5 font-mono text-[22px] font-medium text-ink">{queue?.total ?? '—'}</p>
          <p className="mt-1 text-[11px] text-faint">Queued and active jobs visible to the scheduler</p>
        </div>
        <div className="panel p-4">
          <p className="eyebrow">Max active jobs / worker</p>
          <p className="mt-1.5 font-mono text-[22px] font-medium text-ink">
            {String(policy.max_active_jobs_per_worker ?? '—')}
          </p>
          <p className="mt-1 text-[11px] text-faint">Reservations enforce per-worker capacity</p>
        </div>
        <div className="panel p-4">
          <p className="eyebrow">Max active jobs / owner</p>
          <p className="mt-1.5 font-mono text-[22px] font-medium text-ink">
            {String(policy.max_active_jobs_per_owner ?? '—')}
          </p>
          <p className="mt-1 text-[11px] text-faint">Fairness limit against one owner monopolizing workers</p>
        </div>
      </section>

      {policy.note ? (
        <Alert variant="info">
          <p>{String(policy.note)}</p>
          <p className="mt-1 text-[11px] text-faint">
            Priority order: {Array.isArray(policy.priority_order) ? policy.priority_order.join(' → ') : 'high → normal → low'}.
            Runtime ceiling: {String(policy.max_job_duration_minutes ?? '—')} minutes.
          </p>
        </Alert>
      ) : null}

      <section aria-label="Scheduler queue">
        {loading && !queue ? (
          <div className="panel space-y-2 p-4">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : items.length === 0 ? (
          <div className="panel">
            <EmptyState
              icon={ListFilter}
              title="Nothing in the scheduler queue"
              description="Create and dispatch a training job to see queue positions, eligible workers, rejected workers, and scheduling reasons here."
            />
          </div>
        ) : (
          <div className="space-y-3">
            {items.map((job) => {
              const expanded = expandedId === job.training_job_id;
              return (
                <article key={job.training_job_id} className="panel p-4 sm:p-5">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {job.queue_position !== null ? (
                          <Badge tone="accent">queue #{job.queue_position}</Badge>
                        ) : (
                          <Badge tone="outline">{job.status}</Badge>
                        )}
                        <Badge tone={PRIORITY_TONES[job.priority] ?? 'outline'}>{job.priority} priority</Badge>
                        <Badge tone="outline">{job.strategy}</Badge>
                        {job.dispatch_requested ? <Badge tone="accent">dispatched</Badge> : <Badge tone="neutral">not dispatched</Badge>}
                        {job.assigned_worker_id ? (
                          <Badge tone="success">assigned {job.assigned_worker_id.slice(0, 8)}</Badge>
                        ) : (
                          <Badge tone="warning">waiting</Badge>
                        )}
                      </div>
                      <h2 className="mt-2 break-words text-[13.5px] font-medium text-ink">
                        {job.model_name} · {job.model_version}
                      </h2>
                      <p className="mt-0.5 break-all font-mono text-[10.5px] text-faint">
                        job {job.training_job_id} · mirror {job.job_id} · created {formatDateTime(job.created_at)}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2 font-mono text-[11px] text-muted">
                      {job.queue_position !== null ? (
                        <span>waiting {formatNumber(Math.round(job.waiting_seconds))}s</span>
                      ) : null}
                      <Button size="sm" variant="secondary" onClick={() => setExpandedId(expanded ? null : job.training_job_id)}>
                        {expanded ? 'Hide worker decisions' : `Workers (${job.eligible_workers.length} eligible / ${job.rejected_workers.length} rejected)`}
                      </Button>
                    </div>
                  </div>

                  <div className="mt-3 rounded-md border border-line bg-canvas px-3 py-2.5">
                    <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                      {job.assigned_worker_id ? 'Assignment reason' : 'Selection reason'}
                    </p>
                    <p className="mt-1 text-[12px] leading-5 text-subtle">
                      {job.schedule_reason ?? job.selection_reason ?? 'No scheduling decision recorded yet.'}
                    </p>
                  </div>

                  <div className="mt-3">
                    <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                      Declared resource requirements
                    </p>
                    <div className="mt-1.5">
                      <Requirements job={job} />
                    </div>
                  </div>

                  {expanded || job.rejected_workers.length > 0 ? (
                    <div className="mt-3 grid gap-3 lg:grid-cols-2">
                      <div>
                        <p className="mb-1.5 text-[11.5px] font-medium text-subtle">Eligible workers</p>
                        <WorkerDecisionList workers={job.eligible_workers} kind="eligible" />
                      </div>
                      <div>
                        <p className="mb-1.5 text-[11.5px] font-medium text-subtle">Rejected workers and reasons</p>
                        <WorkerDecisionList
                          workers={expanded ? job.rejected_workers : job.rejected_workers.slice(0, 3)}
                          kind="rejected"
                        />
                      </div>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
