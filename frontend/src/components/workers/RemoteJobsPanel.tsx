import { useCallback, useEffect, useState } from 'react';
import { Play, RefreshCw, Send, Square } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select } from '@/components/ui/Field';
import { useToast } from '@/context/ToastContext';
import { ApiError, workersApi } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import type {
  RemoteJobKind,
  RemoteJobResponse,
  RemoteJobStatus,
  WorkerResponse,
} from '@/lib/types';

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    return caught.code ? `${caught.message} (${caught.code})` : caught.message;
  }
  if (caught instanceof Error) return caught.message;
  return fallback;
}

const JOB_STATUS_TONES: Record<RemoteJobStatus, 'neutral' | 'accent' | 'success' | 'warning' | 'danger'> = {
  queued: 'warning',
  running: 'accent',
  completed: 'success',
  failed: 'danger',
  cancelled: 'neutral',
};

const KIND_LABELS: Record<RemoteJobKind, string> = {
  hardware_test: 'Hardware test',
  training_smoke: 'Training smoke test',
};

function isActiveJob(job: RemoteJobResponse): boolean {
  return job.status === 'queued' || job.status === 'running';
}

export function RemoteJobsPanel({ worker }: { worker: WorkerResponse }) {
  const { push } = useToast();
  const [jobs, setJobs] = useState<RemoteJobResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<RemoteJobKind>('hardware_test');
  const [durationSeconds, setDurationSeconds] = useState('5');
  const [steps, setSteps] = useState('20');
  const [device, setDevice] = useState<'auto' | 'cpu' | 'cuda'>('auto');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  const online = worker.status === 'online' && worker.heartbeat_fresh;
  const canSend = online && worker.status !== 'revoked' && worker.enabled;

  const load = useCallback(
    async (signal?: AbortSignal, quiet = false) => {
      if (!quiet) setLoading(true);
      try {
        const response = await workersApi.remoteJobs(worker.id, signal);
        setJobs(response.items);
        setError(null);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(friendly(caught, 'Could not load remote jobs for this worker.'));
      } finally {
        if (!quiet) setLoading(false);
      }
    },
    [worker.id],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const hasActive = jobs.some(isActiveJob);
  useEffect(() => {
    if (!hasActive) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      if (!controller.signal.aborted) void load(controller.signal, true);
    }, 2000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [hasActive, load]);

  const duration = Number(durationSeconds);
  const stepCount = Number(steps);
  const durationValid = Number.isInteger(duration) && duration >= 1 && duration <= 60;
  const stepsValid = Number.isInteger(stepCount) && stepCount >= 1 && stepCount <= 200;
  const formValid = kind === 'hardware_test' ? durationValid && stepsValid : stepsValid;

  const sendJob = async () => {
    if (!formValid) return;
    setSendError(null);
    setSending(true);
    try {
      const created = await workersApi.createRemoteJob(worker.id, {
        kind,
        duration_seconds: kind === 'hardware_test' ? duration : 5,
        steps: kind === 'training_smoke' ? stepCount : 20,
        device,
      });
      setJobs((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      push({ kind: 'success', title: `${KIND_LABELS[kind]} queued for ${worker.display_name}` });
    } catch (caught) {
      setSendError(friendly(caught, 'The remote job could not be sent.'));
    } finally {
      setSending(false);
    }
  };

  const cancelJob = async (job: RemoteJobResponse) => {
    setCancellingId(job.id);
    try {
      const updated = await workersApi.cancelRemoteJob(worker.id, job.id);
      setJobs((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      push({ kind: 'success', title: 'Remote job cancelled or cancellation requested.' });
    } catch (caught) {
      push({ kind: 'error', title: friendly(caught, 'The remote job could not be cancelled.') });
    } finally {
      setCancellingId(null);
    }
  };

  return (
    <section className="space-y-4" aria-label="Remote jobs">
      <div className="rounded-md border border-line bg-canvas p-3.5">
        <h3 className="text-[12.5px] font-medium text-ink">Send an isolated job to this worker</h3>
        <p className="mt-1 text-[11.5px] leading-5 text-faint">
          Only allowlisted operations run on the agent: a bounded hardware test or a bounded PyTorch
          training smoke test. Jobs run in a dedicated isolated workspace with CPU, memory, disk, and
          time limits. Nothing starts automatically when the worker connects.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Job kind">
            <Select
              value={kind}
              onChange={(event) => setKind(event.target.value as RemoteJobKind)}
              disabled={sending}
            >
              <option value="hardware_test">Hardware test</option>
              <option value="training_smoke">Training smoke test</option>
            </Select>
          </Field>
          {kind === 'hardware_test' ? (
            <Field
              label="Duration (seconds)"
              error={!durationValid ? 'Enter a whole number from 1 to 60.' : undefined}
            >
              <Input
                type="number"
                min={1}
                max={60}
                step={1}
                value={durationSeconds}
                onChange={(event) => setDurationSeconds(event.target.value)}
                disabled={sending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          ) : (
            <Field
              label="Steps"
              error={!stepsValid ? 'Enter a whole number from 1 to 200.' : undefined}
            >
              <Input
                type="number"
                min={1}
                max={200}
                step={1}
                value={steps}
                onChange={(event) => setSteps(event.target.value)}
                disabled={sending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          )}
          <Field label="Device">
            <Select
              value={device}
              onChange={(event) => setDevice(event.target.value as 'auto' | 'cpu' | 'cuda')}
              disabled={sending}
            >
              <option value="auto">Auto (verified CUDA, else CPU)</option>
              <option value="cpu">CPU only</option>
              <option value="cuda">CUDA (requires verified GPU)</option>
            </Select>
          </Field>
          <div className="flex items-end">
            <Button
              onClick={() => void sendJob()}
              loading={sending}
              disabled={!canSend || !formValid}
              className="w-full"
            >
              <Send size={13} aria-hidden="true" />
              Send job
            </Button>
          </div>
        </div>
        {kind === 'training_smoke' ? (
          <p className="mt-2 text-[11px] leading-4 text-faint">
            A training smoke test requires PyTorch on the worker and is rejected if PyTorch is not
            detected. Steps are capped at 200 and the whole job is time-limited.
          </p>
        ) : null}
        {!canSend ? (
          <p className="mt-2 text-[11px] leading-4 text-warning-bright">
            This worker must be enabled, not revoked, and online with a fresh heartbeat before jobs
            can be sent.
          </p>
        ) : null}
        {sendError ? (
          <Alert variant="error" className="mt-3">
            {sendError}
          </Alert>
        ) : null}
      </div>

      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[12.5px] font-medium text-ink">Remote job history</h3>
          <Button variant="ghost" size="sm" onClick={() => void load()} loading={loading}>
            <RefreshCw size={12} aria-hidden="true" />
            Refresh
          </Button>
        </div>
        {error ? (
          <Alert variant="error" className="mt-2">
            {error}
          </Alert>
        ) : null}
        {jobs.length === 0 && !loading ? (
          <p className="mt-2 rounded-md border border-dashed border-line px-3 py-3 text-[11.5px] text-faint">
            No remote jobs have been sent to this worker yet.
          </p>
        ) : null}
        <ul className="mt-2 space-y-2">
          {jobs.map((job) => (
            <li key={job.id} className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[12px] font-medium text-ink">{KIND_LABELS[job.kind]}</span>
                    <Badge tone={JOB_STATUS_TONES[job.status]} dot>
                      {job.status}
                    </Badge>
                    {job.cancel_requested && job.status === 'running' ? (
                      <Badge tone="warning">cancel requested</Badge>
                    ) : null}
                  </div>
                  <p className="mt-0.5 font-mono text-[10px] text-faint">
                    {job.id.slice(0, 8)} - queued {formatDateTime(job.created_at)}
                    {job.started_at ? ` - started ${formatDateTime(job.started_at)}` : ''}
                    {job.finished_at ? ` - finished ${formatDateTime(job.finished_at)}` : ''}
                  </p>
                </div>
                {isActiveJob(job) ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={cancellingId === job.id}
                    onClick={() => void cancelJob(job)}
                  >
                    {job.status === 'running' ? (
                      <Square size={12} aria-hidden="true" />
                    ) : (
                      <Play size={12} aria-hidden="true" />
                    )}
                    {job.status === 'running' ? 'Request cancel' : 'Cancel'}
                  </Button>
                ) : null}
              </div>
              <div className="mt-2">
                <div
                  role="progressbar"
                  aria-label={`${KIND_LABELS[job.kind]} progress`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(job.progress)}
                  className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
                >
                  <div
                    className={
                      job.status === 'failed'
                        ? 'h-full rounded-full bg-danger transition-[width] duration-300'
                        : job.status === 'completed'
                          ? 'h-full rounded-full bg-success transition-[width] duration-300'
                          : 'h-full rounded-full bg-accent transition-[width] duration-300'
                    }
                    style={{ width: `${Math.max(0, Math.min(100, job.progress))}%` }}
                  />
                </div>
                <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
                  <span>{job.progress_message || 'No progress message yet.'}</span>
                  <span className="font-mono text-[10px] text-faint">{job.progress}%</span>
                </div>
              </div>
              {job.error_message ? (
                <p className="mt-2 rounded border border-danger/25 bg-danger-soft px-2.5 py-2 text-[11.5px] leading-4 text-danger-bright">
                  {job.error_code ? `${job.error_code}: ` : ''}
                  {job.error_message}
                </p>
              ) : null}
              {job.result ? (
                <pre className="mt-2 max-h-[200px] overflow-auto rounded border border-line bg-surface px-2.5 py-2 font-mono text-[10.5px] leading-4 text-muted">
                  {JSON.stringify(job.result, null, 2)}
                </pre>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
