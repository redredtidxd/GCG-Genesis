import { useEffect, useMemo, useRef, useState } from 'react';
import { Activity, RefreshCw, Server, Wifi, WifiOff } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, eventsApi, workersApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { JobEvent, TrainingJob, WorkerResponse } from '@/lib/types';

type ConnectionState = 'connecting' | 'live' | 'reconnecting' | 'rest_fallback';

const CONNECTION_META: Record<
  ConnectionState,
  { label: string; tone: 'neutral' | 'accent' | 'success' | 'warning'; hint: string }
> = {
  connecting: {
    label: 'Connecting',
    tone: 'accent',
    hint: 'Opening the owner-scoped WebSocket event stream.',
  },
  live: {
    label: 'Live WebSocket',
    tone: 'success',
    hint: 'Receiving persistent events in real time with cursor replay.',
  },
  reconnecting: {
    label: 'Reconnecting',
    tone: 'warning',
    hint: 'The socket closed. The client resumes from the last persistent event cursor.',
  },
  rest_fallback: {
    label: 'REST fallback',
    tone: 'neutral',
    hint: 'WebSocket is unavailable. The REST event API keeps the history current.',
  },
};

function websocketUrl(jobId: string, afterId: number): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const params = new URLSearchParams({ job_id: jobId, after_id: String(afterId) });
  return `${scheme}://${window.location.host}/api/v1/ws/events?${params.toString()}`;
}

function formatMetric(value: unknown, suffix = ''): string {
  if (value === null || value === undefined) return 'Unavailable';
  if (typeof value === 'number' && Number.isFinite(value)) {
    return `${formatNumber(Math.round(value * 100) / 100)}${suffix}`;
  }
  return `${String(value)}${suffix}`;
}

function eventTone(type: string): 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline' {
  if (type.includes('failed') || type.includes('expired')) return 'danger';
  if (type.includes('completed') || type.includes('saved')) return 'success';
  if (type.includes('waiting') || type.includes('cancel') || type.includes('requeued')) return 'warning';
  if (type.includes('assigned') || type.includes('started') || type.includes('accepted')) return 'accent';
  return 'outline';
}

function WorkerMonitoring({ job }: { job: TrainingJob }) {
  const [worker, setWorker] = useState<WorkerResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const workerId = job.assigned_worker_id;
    if (!workerId) {
      setWorker(null);
      setError(null);
      setLoading(false);
      return;
    }
    let active = true;
    const controller = new AbortController();
    const load = async (showLoading: boolean) => {
      if (showLoading) setLoading(true);
      try {
        const data = await workersApi.get(workerId, controller.signal);
        if (!active) return;
        setWorker(data);
        setError(null);
      } catch (caught) {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) return;
        setError(caught instanceof ApiError || caught instanceof Error ? caught.message : 'Could not load worker.');
      } finally {
        if (active) setLoading(false);
      }
    };
    void load(true);
    const timer = window.setInterval(() => void load(false), 5000);
    return () => {
      active = false;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [job.assigned_worker_id]);

  if (!job.assigned_worker_id) {
    return (
      <div className="rounded-md border border-dashed border-line px-3.5 py-4">
        <p className="text-[12px] font-medium text-subtle">No worker assigned</p>
        <p className="mt-1 text-[11.5px] leading-5 text-muted">
          {job.schedule_reason ??
            'The scheduler has not assigned a compatible worker. The job stays queued until one is eligible.'}
        </p>
      </div>
    );
  }
  if (loading && !worker) return <Skeleton className="h-40 w-full" />;
  if (error && !worker) return <Alert variant="error">{error}</Alert>;
  if (!worker) return null;

  const utilization = worker.resource_utilization as
    | {
        cpu_utilization_percent?: number | null;
        ram_used_mb?: number | null;
        ram_available_mb?: number | null;
        disk_free_mb?: number | null;
        disk_total_mb?: number | null;
        process_status?: string;
      }
    | null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[13px] font-medium text-ink">{worker.display_name}</p>
          <p className="mt-0.5 break-all font-mono text-[10.5px] text-faint">
            {worker.name} · {worker.id.slice(0, 8)} · {worker.environment}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge tone={worker.heartbeat_fresh ? 'success' : 'warning'} dot>
            {worker.connection_status}
          </Badge>
          {worker.maintenance_mode ? <Badge tone="warning">maintenance</Badge> : null}
        </div>
      </div>

      {error ? <Alert variant="warning">{error} Showing the last loaded worker snapshot.</Alert> : null}

      <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-[11.5px] leading-4">
        <div>
          <dt className="text-faint">Hardware</dt>
          <dd className="mt-0.5 text-subtle">
            {worker.hardware.cpu_count ?? '—'} CPU · {worker.hardware.ram_total_mb ?? '—'} MB RAM ·{' '}
            {worker.hardware.gpus.length} GPU detected
          </dd>
        </div>
        <div>
          <dt className="text-faint">CUDA / PyTorch</dt>
          <dd className="mt-0.5 text-subtle">
            {worker.hardware.cuda_available ? `CUDA ${worker.hardware.cuda_version ?? ''}` : 'CUDA unavailable'} ·{' '}
            {worker.hardware.torch_installed ? worker.hardware.torch_version ?? 'PyTorch' : 'PyTorch missing'}
          </dd>
        </div>
        <div>
          <dt className="text-faint">Capabilities</dt>
          <dd className="mt-0.5 text-subtle">
            {worker.capabilities.precisions.join(', ') || 'none'} ·{' '}
            {worker.capabilities.supported_strategies.join(', ') || 'no strategies'}
          </dd>
        </div>
        <div>
          <dt className="text-faint">Last heartbeat</dt>
          <dd className="mt-0.5 text-subtle">
            {worker.last_heartbeat_at ? formatDateTime(worker.last_heartbeat_at) : 'Never'}
          </dd>
        </div>
      </dl>

      <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
        <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Reported utilization</p>
        <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11.5px] text-subtle sm:grid-cols-3">
          <span>CPU: {formatMetric(utilization?.cpu_utilization_percent, '%')}</span>
          <span>RAM used: {formatMetric(utilization?.ram_used_mb, ' MB')}</span>
          <span>RAM free: {formatMetric(utilization?.ram_available_mb, ' MB')}</span>
          <span>Disk free: {formatMetric(utilization?.disk_free_mb, ' MB')}</span>
          <span>Process: {utilization?.process_status ?? 'Unavailable'}</span>
          <span>
            {worker.current_job_id
              ? `Current ${worker.current_task_kind ?? 'job'}: ${worker.current_job_id.slice(0, 8)}`
              : 'Current job: none'}
          </span>
        </div>
        <p className="mt-2 text-[10.5px] leading-4 text-faint">
          “Unavailable” means the worker could not measure the value. It is never replaced with zero.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 text-[11.5px]">
        <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
          <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Available now</p>
          <p className="mt-1 text-subtle">
            {worker.available_resources.cpu_cores ?? '—'} CPU cores ·{' '}
            {worker.available_resources.ram_mb ?? '—'} MB RAM
          </p>
          {worker.available_resources.gpus.length > 0 ? (
            <ul className="mt-1.5 space-y-1 text-[11px] text-muted">
              {worker.available_resources.gpus.map((gpu) => (
                <li key={gpu.index}>
                  GPU {gpu.index} {gpu.name}:{' '}
                  {gpu.runtime_available ? `${gpu.free_vram_mb} MB free` : 'not runtime available'}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
          <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
            Active reservations
          </p>
          {worker.active_reservations.length === 0 ? (
            <p className="mt-1 text-muted">No active reservations.</p>
          ) : (
            <ul className="mt-1.5 space-y-1.5 text-[11px] text-muted">
              {worker.active_reservations.map((reservation) => (
                <li key={reservation.id} className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-mono text-subtle">
                    {reservation.resource_type} × {reservation.units}
                  </span>
                  <span className="font-mono text-[10px] text-faint">
                    fence {reservation.fencing_token}
                    {reservation.training_job_id
                      ? ` · job ${reservation.training_job_id.slice(0, 8)}`
                      : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export function LiveTrainingPanel({ job }: { job: TrainingJob }) {
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [cursor, setCursor] = useState(0);
  const [restError, setRestError] = useState<string | null>(null);
  const cursorRef = useRef(0);
  const reconnectAttempt = useRef(0);
  const jobIdRef = useRef(job.id);

  useEffect(() => {
    jobIdRef.current = job.id;
    cursorRef.current = 0;
    setEvents([]);
    setCursor(0);
    setConnection('connecting');
    setRestError(null);
  }, [job.id]);

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let fallbackTimer: number | null = null;
    let pingTimer: number | null = null;
    let abortController = new AbortController();

    const mergeEvents = (incoming: JobEvent[]) => {
      if (incoming.length === 0) return;
      setEvents((current) => {
        const seen = new Set(current.map((item) => item.id));
        const merged = [...current];
        for (const item of incoming) {
          if (!seen.has(item.id)) {
            seen.add(item.id);
            merged.push(item);
          }
          if (item.id > cursorRef.current) {
            cursorRef.current = item.id;
          }
        }
        merged.sort((a, b) => a.id - b.id);
        return merged.slice(-150);
      });
      setCursor(cursorRef.current);
    };

    const fetchRest = async () => {
      try {
        const page = await eventsApi.jobEvents(job.id, cursorRef.current, 100, abortController.signal);
        mergeEvents(page.items);
        setRestError(null);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setRestError(caught instanceof ApiError || caught instanceof Error ? caught.message : 'Event API unavailable.');
      }
    };

    const startFallback = () => {
      if (fallbackTimer !== null) return;
      setConnection('rest_fallback');
      void fetchRest();
      fallbackTimer = window.setInterval(() => void fetchRest(), 3000);
    };

    const clearFallback = () => {
      if (fallbackTimer !== null) {
        window.clearInterval(fallbackTimer);
        fallbackTimer = null;
      }
    };

    const connect = () => {
      if (disposed) return;
      try {
        socket = new WebSocket(websocketUrl(jobIdRef.current, cursorRef.current));
      } catch {
        startFallback();
        scheduleReconnect();
        return;
      }
      socket.onopen = () => {
        reconnectAttempt.current = 0;
        clearFallback();
        setConnection('live');
      };
      socket.onmessage = (event) => {
        let message: Record<string, unknown>;
        try {
          message = JSON.parse(String(event.data)) as Record<string, unknown>;
        } catch {
          return;
        }
        if (message.type === 'event' && message.event && typeof message.event === 'object') {
          mergeEvents([message.event as JobEvent]);
        } else if (message.type === 'connected' || message.type === 'ready') {
          if (typeof message.cursor === 'number' && message.cursor > cursorRef.current) {
            cursorRef.current = message.cursor;
            setCursor(message.cursor);
          }
          setConnection('live');
        }
      };
      socket.onclose = () => {
        if (disposed) return;
        socket = null;
        startFallback();
        scheduleReconnect();
      };
      socket.onerror = () => {
        if (socket) socket.close();
      };
      if (pingTimer !== null) window.clearInterval(pingTimer);
      pingTimer = window.setInterval(() => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: 'ping' }));
        }
      }, 10000);
    };

    const scheduleReconnect = () => {
      if (disposed || reconnectTimer !== null) return;
      // Fallback polling starts after a short grace period; the socket reconnects
      // with exponential backoff from the last persistent cursor.
      reconnectAttempt.current += 1;
      const delay = Math.min(10000, 1000 * 2 ** Math.min(reconnectAttempt.current, 4));
      setConnection('reconnecting');
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, delay);
    };

    connect();
    return () => {
      disposed = true;
      abortController.abort();
      abortController = new AbortController();
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (fallbackTimer !== null) window.clearInterval(fallbackTimer);
      if (pingTimer !== null) window.clearInterval(pingTimer);
      if (socket) {
        socket.onclose = null;
        socket.close();
      }
    };
  }, [job.id]);

  const ordered = useMemo(() => [...events].reverse(), [events]);
  const meta = CONNECTION_META[connection];

  return (
    <section className="panel p-4 sm:p-5" aria-label="Live monitoring">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="eyebrow">Live monitoring</p>
          <h2 className="mt-1 flex items-center gap-2 text-[14px] font-semibold tracking-[-0.01em] text-ink">
            <Activity size={15} className="text-accent" aria-hidden="true" />
            Worker, reservations, and job events
          </h2>
          <p className="mt-1 max-w-[700px] text-[11.5px] leading-4 text-faint">{meta.hint}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={meta.tone} dot>
            {connection === 'live' ? <Wifi size={11} aria-hidden="true" /> : <WifiOff size={11} aria-hidden="true" />}
            {meta.label}
          </Badge>
          <Badge tone="outline">cursor {cursor}</Badge>
          <Button size="sm" variant="ghost" onClick={() => window.location.reload()}>
            <RefreshCw size={12} aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </div>

      {restError ? (
        <Alert variant="warning" className="mt-3">
          {restError}
        </Alert>
      ) : null}

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.15fr_1fr]">
        <div className="min-w-0">
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-[12.5px] font-medium text-ink">Job event history</h3>
            <span className="font-mono text-[10px] text-faint">{events.length} loaded</span>
          </div>
          <p className="mt-0.5 text-[11px] text-faint">
            Persistent events from the REST cursor stream. Reconnect replays missed events after the last cursor.
          </p>
          <div className="mt-2 max-h-[320px] overflow-y-auto rounded-md border border-line bg-canvas">
            {ordered.length === 0 ? (
              <p className="px-3 py-4 text-[12px] text-faint">
                No job events recorded yet. Events appear as the job is queued, assigned, executed, and checkpointed.
              </p>
            ) : (
              <ul className="divide-y divide-line">
                {ordered.map((event) => (
                  <li key={event.id} className="px-3 py-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={eventTone(event.event_type)}>{event.event_type}</Badge>
                      <span className="font-mono text-[9.5px] text-faint">#{event.id}</span>
                      <span className="ml-auto font-mono text-[10px] text-faint">
                        {formatDateTime(event.created_at)}
                      </span>
                    </div>
                    <p className="mt-1 text-[11.5px] leading-4 text-subtle">{event.summary}</p>
                    {event.worker_id ? (
                      <p className="mt-0.5 font-mono text-[10px] text-faint">
                        worker {event.worker_id.slice(0, 8)}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <Server size={13} className="text-faint" aria-hidden="true" />
            <h3 className="text-[12.5px] font-medium text-ink">Current worker and reservations</h3>
          </div>
          <p className="mt-0.5 text-[11px] text-faint">
            Scheduler reason: {job.schedule_reason ?? 'Not recorded yet.'}
          </p>
          <div className="mt-2 space-y-3">
            <div className="rounded-md border border-line bg-canvas px-3 py-2 text-[11.5px] text-subtle">
              <span className="font-mono text-[10.5px] text-faint">priority</span> {job.priority} ·{' '}
              <span className="font-mono text-[10.5px] text-faint">assigned worker</span>{' '}
              {job.assigned_worker_id ? job.assigned_worker_id.slice(0, 8) : 'none'} ·{' '}
              <span className="font-mono text-[10.5px] text-faint">resumed</span>{' '}
              {job.resumed_from_checkpoint_id ? 'from checkpoint' : 'new run'}
            </div>
            <WorkerMonitoring job={job} />
          </div>
        </div>
      </div>
    </section>
  );
}
