import { useCallback, useEffect, useMemo, useState } from 'react';
import { FlaskConical, Plus, RefreshCw, Square } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { Field } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, evaluationsApi, eventsApi, experimentsApi, trainingApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type {
  Checkpoint,
  EvaluationRun,
  EvaluationSplit,
  EvaluationStatus,
  Experiment,
  JobEvent,
  TrainingJob,
} from '@/lib/types';

const STATUS_TONES: Record<EvaluationStatus, 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline'> = {
  queued: 'outline',
  running: 'accent',
  completed: 'success',
  failed: 'danger',
  cancelled: 'neutral',
  interrupted: 'warning',
};

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return `${caught.message} (${caught.code})`;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function metricText(value: unknown, digits = 4): string {
  const n = num(value);
  if (n === null) return '—';
  return digits === 0 ? formatNumber(Math.round(n)) : n.toFixed(digits);
}

export default function EvaluationsPage() {
  const { push } = useToast();
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [total, setTotal] = useState(0);
  const [jobs, setJobs] = useState<TrainingJob[]>([]);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<EvaluationRun | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [cancelBusy, setCancelBusy] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [checkpointsLoading, setCheckpointsLoading] = useState(false);
  const [form, setForm] = useState({
    jobId: '',
    checkpointId: '',
    experimentId: '',
    name: '',
    split: 'validation' as EvaluationSplit,
    microBatchSize: '2',
    maxSequences: '32',
    maxRuntimeMinutes: '10',
  });
  const [tick, setTick] = useState(0);
  const [detailTick, setDetailTick] = useState(0);

  const load = useCallback(async (signal?: AbortSignal, quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const [runPage, jobPage, expPage] = await Promise.all([
        evaluationsApi.list({ limit: 100, signal }),
        trainingApi.listJobs({ limit: 100, signal }),
        experimentsApi.list({ limit: 100, signal }),
      ]);
      setRuns(runPage.items);
      setTotal(runPage.total);
      setJobs(jobPage.items);
      setExperiments(expPage.items);
      setError(null);
      setSelectedId((current) => {
        if (current && runPage.items.some((item) => item.id === current)) return current;
        return runPage.items[0]?.id ?? null;
      });
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setError(friendly(caught, 'Could not load evaluations.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => {
      void load(undefined, true);
      setDetailTick((value) => value + 1);
    }, 4000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load, tick]);

  useEffect(() => {
    if (!selectedId) {
      setSelected(null);
      setEvents([]);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setDetailLoading(true);
    Promise.all([
      evaluationsApi.get(selectedId, controller.signal),
      eventsApi.evaluationEvents(selectedId, 0, 100, controller.signal),
    ])
      .then(([run, eventPage]) => {
        if (!active) return;
        setSelected(run);
        setEvents(eventPage.items);
      })
      .catch((caught) => {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) return;
        push({ kind: 'error', title: friendly(caught, 'Could not load the evaluation run.') });
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [selectedId, tick, detailTick, push]);

  useEffect(() => {
    if (!modalOpen) return;
    const completed = jobs.filter((job) => job.status === 'completed');
    const jobId = form.jobId && completed.some((job) => job.id === form.jobId) ? form.jobId : completed[0]?.id ?? '';
    if (jobId !== form.jobId) {
      setForm((current) => ({ ...current, jobId, checkpointId: '' }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modalOpen]);

  useEffect(() => {
    if (!modalOpen || !form.jobId) {
      setCheckpoints([]);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setCheckpointsLoading(true);
    trainingApi
      .listCheckpoints({ training_job_id: form.jobId, limit: 100, signal: controller.signal })
      .then((page) => {
        if (active) setCheckpoints(page.items.filter((cp) => cp.verification_status !== 'failed'));
      })
      .catch(() => {
        if (active) setCheckpoints([]);
      })
      .finally(() => {
        if (active) setCheckpointsLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [modalOpen, form.jobId]);

  const sourceJob = useMemo(() => jobs.find((job) => job.id === form.jobId) ?? null, [jobs, form.jobId]);

  const openCreate = () => {
    setFormError(null);
    setForm((current) => ({ ...current, jobId: '', checkpointId: '', name: '' }));
    setModalOpen(true);
  };

  const submitCreate = async () => {
    setFormError(null);
    if (!sourceJob) {
      setFormError('Choose a completed training job to provide the model, dataset, and pipeline references.');
      return;
    }
    const microBatchSize = Number(form.microBatchSize);
    const maxSequences = form.maxSequences.trim() ? Number(form.maxSequences) : null;
    const maxRuntimeMinutes = Number(form.maxRuntimeMinutes);
    if (!Number.isInteger(microBatchSize) || microBatchSize < 1) {
      setFormError('Micro-batch size must be a positive whole number.');
      return;
    }
    if (maxSequences !== null && (!Number.isInteger(maxSequences) || maxSequences < 1)) {
      setFormError('Max sequences must be a positive whole number, or empty for the whole split.');
      return;
    }
    if (!Number.isInteger(maxRuntimeMinutes) || maxRuntimeMinutes < 1) {
      setFormError('Max runtime must be a positive whole number of minutes.');
      return;
    }
    setCreating(true);
    try {
      const created = await evaluationsApi.create({
        project_id: sourceJob.project_id,
        experiment_id: form.experimentId || null,
        name: form.name.trim() || null,
        model_id: sourceJob.model_id,
        model_version_id: sourceJob.model_version_id,
        checkpoint_id: form.checkpointId || null,
        dataset_version_id: sourceJob.dataset_version_id,
        pipeline_run_id: sourceJob.pipeline_run_id,
        split: form.split,
        config: {
          micro_batch_size: microBatchSize,
          max_sequences: maxSequences,
          max_runtime_minutes: maxRuntimeMinutes,
        },
      });
      setModalOpen(false);
      setSelectedId(created.id);
      push({ kind: 'success', title: 'Evaluation queued. It runs real forward passes and stores measured metrics.' });
      setTick((value) => value + 1);
    } catch (caught) {
      setFormError(friendly(caught, 'Could not create the evaluation.'));
    } finally {
      setCreating(false);
    }
  };

  const cancelSelected = async () => {
    if (!selected) return;
    setCancelBusy(true);
    try {
      const updated = await evaluationsApi.cancel(selected.id);
      setSelected(updated);
      push({ kind: 'success', title: 'Evaluation cancellation processed.' });
      setTick((value) => value + 1);
    } catch (caught) {
      push({ kind: 'error', title: friendly(caught, 'Could not cancel the evaluation.') });
    } finally {
      setCancelBusy(false);
    }
  };

  const completedJobs = jobs.filter((job) => job.status === 'completed');
  const metrics = selected?.metrics ?? null;
  const gpu = useMemo(
    () =>
      runs.filter((run) => run.status === 'completed' && run.metrics).slice(0, 8),
    [runs],
  ) as EvaluationRun[];

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operate · M6 Evaluations"
        title="Evaluations"
        description="Run independent evaluation jobs on stored model weights or M5 checkpoints over completed dataset pipeline artifacts. Metrics come from real forward passes; training loss alone never proves model quality."
        actions={
          <>
            <Button variant="secondary" onClick={() => setTick((value) => value + 1)} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={openCreate}>
              <Plus size={15} aria-hidden="true" />
              New evaluation
            </Button>
          </>
        }
      />

      {error ? <Alert variant="error">{error}</Alert> : null}

      <section className="panel overflow-hidden" aria-label="Evaluation runs">
        {loading && runs.length === 0 ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : runs.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title="No evaluation runs yet"
            description="Create an evaluation from a completed training job. You can evaluate a saved checkpoint or the base model weights on the train, validation, or test split of the job's dataset pipeline artifact."
            action={
              <Button onClick={openCreate}>
                <Plus size={15} aria-hidden="true" />
                New evaluation
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse text-left">
              <caption className="sr-only">Owner-scoped evaluation runs</caption>
              <thead>
                <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Evaluation</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Model / checkpoint</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Dataset split</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Loss</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Perplexity</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Sequences</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {runs.map((run) => (
                  <tr
                    key={run.id}
                    className={
                      run.id === selectedId
                        ? 'cursor-pointer bg-raised/70'
                        : 'cursor-pointer transition-colors hover:bg-raised/35'
                    }
                    onClick={() => setSelectedId(run.id)}
                  >
                    <td className="px-4 py-3 sm:px-5">
                      <button
                        type="button"
                        onClick={() => setSelectedId(run.id)}
                        className="block max-w-[240px] truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright"
                      >
                        {run.name}
                      </button>
                      <p className="mt-0.5 break-all font-mono text-[10px] text-faint">{run.id.slice(0, 8)} · {run.pipeline_run_id.slice(0, 8)}</p>
                    </td>
                    <td className="px-3 py-3 text-[11.5px] text-subtle">
                      <p>{run.model_name} · {run.model_version}</p>
                      <p className="mt-0.5 font-mono text-[10px] text-faint">
                        {run.checkpoint_id ? `checkpoint ${run.checkpoint_id.slice(0, 8)}` : 'base model weights'}
                      </p>
                    </td>
                    <td className="px-3 py-3 text-[11.5px] text-subtle">
                      {run.dataset_name}
                      <p className="mt-0.5 font-mono text-[10px] text-faint">split {run.split}</p>
                    </td>
                    <td className="px-3 py-3">
                      <Badge tone={STATUS_TONES[run.status]} dot>{run.status}</Badge>
                    </td>
                    <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                      {run.metrics ? metricText(run.metrics.loss) : '—'}
                    </td>
                    <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                      {run.metrics ? metricText(run.metrics.perplexity) : '—'}
                    </td>
                    <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                      {run.metrics ? metricText(run.metrics.sequences_evaluated, 0) : '—'}
                    </td>
                    <td className="px-3 py-3 font-mono text-[10.5px] text-faint">{formatDateTime(run.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="border-t border-line px-4 py-2.5 text-[11px] text-faint sm:px-5">
          {total} evaluation run{total === 1 ? '' : 's'} · execution is independent from training jobs.
        </div>
      </section>

      {selectedId ? (
        <section className="grid gap-4 lg:grid-cols-[1.2fr_1fr]" aria-label="Evaluation details">
          <div className="panel p-4 sm:p-5">
            {detailLoading && !selected ? (
              <Skeleton className="h-56 w-full" />
            ) : selected ? (
              <>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="eyebrow">Evaluation details</p>
                    <h2 className="mt-1 text-[15px] font-semibold tracking-[-0.01em] text-ink">{selected.name}</h2>
                    <p className="mt-1 break-all font-mono text-[10.5px] text-faint">
                      id {selected.id} · job {selected.job_id} · config {selected.config_hash.slice(0, 12)}…
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <Badge tone={STATUS_TONES[selected.status]} dot>{selected.status}</Badge>
                      <Badge tone="outline">split {selected.split}</Badge>
                      <Badge tone="outline">
                        {selected.checkpoint_id ? `checkpoint ${selected.checkpoint_id.slice(0, 8)}` : 'base weights'}
                      </Badge>
                      {selected.experiment_id ? <Badge tone="accent">experiment</Badge> : null}
                    </div>
                  </div>
                  {selected.can_cancel ? (
                    <Button
                      size="sm"
                      variant="dangerGhost"
                      loading={cancelBusy}
                      onClick={() => void cancelSelected()}
                    >
                      <Square size={11} aria-hidden="true" />
                      Cancel evaluation
                    </Button>
                  ) : null}
                </div>

                {selected.status === 'failed' ? (
                  <Alert variant="error" className="mt-3">
                    <p className="font-medium">
                      Evaluation failed{selected.error_code ? ` · ${selected.error_code}` : ''}
                    </p>
                    <p className="mt-0.5">{selected.error_message ?? 'No error message was recorded.'}</p>
                  </Alert>
                ) : null}

                {metrics ? (
                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {[
                      ['Loss', metricText(metrics.loss), selected.split],
                      ['Perplexity', metricText(metrics.perplexity), 'exp(loss)'],
                      ['Target tokens', metricText(metrics.target_tokens, 0), 'scored targets'],
                      ['Tokens evaluated', metricText(metrics.tokens_evaluated, 0), 'including padding mask'],
                      ['Sequences evaluated', metricText(metrics.sequences_evaluated, 0), `batch ${String((selected.config as { micro_batch_size?: number }).micro_batch_size ?? '—')}`],
                      ['Throughput', metrics.sequences_per_second !== undefined && metrics.sequences_per_second !== null ? `${metricText(metrics.sequences_per_second, 2)} seq/s` : '—', 'measured'],
                    ].map(([label, value, hint]) => (
                      <div key={label} className="rounded-md border border-line bg-canvas px-3.5 py-3">
                        <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">{label}</p>
                        <p className="mt-1 font-mono text-[16px] font-medium text-ink">{value}</p>
                        <p className="mt-0.5 text-[10.5px] text-faint">{hint}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-4 rounded-md border border-dashed border-line px-3 py-3 text-[11.5px] leading-5 text-faint">
                    No metrics recorded yet. The evaluation worker stores loss, perplexity, token counts, sequence counts, and throughput after real forward passes finish.
                  </p>
                )}

                <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[11.5px] leading-4">
                  <div>
                    <dt className="text-faint">Model version</dt>
                    <dd className="mt-0.5 text-subtle">{selected.model_name} · {selected.model_version}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Dataset version</dt>
                    <dd className="mt-0.5 text-subtle">{selected.dataset_name} · {selected.dataset_version}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Pipeline run</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">{selected.pipeline_run_id}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Tokenizer</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">{selected.tokenizer_id}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Lease owner</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">{selected.lease_owner ?? '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-faint">Started / finished</dt>
                    <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                      {selected.started_at ? formatDateTime(selected.started_at) : '—'} /{' '}
                      {selected.finished_at ? formatDateTime(selected.finished_at) : '—'}
                    </dd>
                  </div>
                </dl>

                {selected.result_metadata ? (
                  <details className="mt-4 rounded-md border border-line bg-canvas">
                    <summary className="cursor-pointer list-none px-3 py-2 text-[12px] font-medium text-subtle">
                      Result metadata and measurement notes
                    </summary>
                    <pre className="max-h-[220px] overflow-auto border-t border-line px-3 py-2 font-mono text-[10px] leading-4 text-muted">
                      {JSON.stringify(selected.result_metadata, null, 2)}
                    </pre>
                  </details>
                ) : null}
              </>
            ) : null}
          </div>

          <div className="space-y-4">
            <div className="panel p-4 sm:p-5">
              <h3 className="text-[13px] font-medium text-ink">Evaluation events</h3>
              <p className="mt-1 text-[11px] text-faint">
                Persistent owner-scoped events from the evaluation job lifecycle.
              </p>
              {events.length === 0 ? (
                <p className="mt-3 text-[11.5px] text-faint">No events recorded yet.</p>
              ) : (
                <ul className="mt-3 max-h-[340px] space-y-2 overflow-y-auto">
                  {[...events].reverse().map((event) => (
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

            <div className="panel overflow-hidden">
              <div className="px-4 py-3">
                <h3 className="text-[13px] font-medium text-ink">Completed evaluation comparison</h3>
                <p className="mt-1 text-[11px] text-faint">
                  Measured metrics side by side. Different splits and datasets are not directly comparable.
                </p>
              </div>
              {gpu.length === 0 ? (
                <p className="border-t border-line px-4 py-3 text-[11.5px] text-faint">No completed evaluations yet.</p>
              ) : (
                <div className="overflow-x-auto border-t border-line">
                  <table className="w-full min-w-[420px] text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                        <th className="px-3 py-2 font-medium">Evaluation</th>
                        <th className="px-3 py-2 font-medium">Split</th>
                        <th className="px-3 py-2 font-medium">Loss</th>
                        <th className="px-3 py-2 font-medium">Perplexity</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {gpu.map((run) => (
                        <tr key={run.id}>
                          <td className="max-w-[140px] truncate px-3 py-2 text-subtle">{run.name}</td>
                          <td className="px-3 py-2 font-mono text-muted">{run.split}</td>
                          <td className="px-3 py-2 font-mono text-muted">{run.metrics ? metricText(run.metrics.loss) : '—'}</td>
                          <td className="px-3 py-2 font-mono text-muted">{run.metrics ? metricText(run.metrics.perplexity) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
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
        title="New evaluation"
        description="Choose a completed training job for its model, dataset, and pipeline references, then evaluate a checkpoint or the base model on one split."
        size="lg"
      >
        <div className="space-y-4">
          {formError ? <Alert variant="error">{formError}</Alert> : null}
          {completedJobs.length === 0 ? (
            <Alert variant="warning">
              No completed training jobs are available. Complete a training job first so the evaluation has real model, dataset, and pipeline references.
            </Alert>
          ) : null}
          <Field label="Source training job" hint="Provides project, model version, dataset version, and pipeline run references.">
            <select
              className="control"
              value={form.jobId}
              onChange={(event) => setForm((current) => ({ ...current, jobId: event.target.value, checkpointId: '' }))}
            >
              <option value="">Select a completed job…</option>
              {completedJobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.model_name} · {job.model_version} · {job.dataset_name} · step {job.current_step}/{job.max_steps} · {job.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </Field>
          <Field
            label="Checkpoint"
            hint={checkpointsLoading ? 'Loading checkpoints…' : 'Base model uses the initial model weights without training state.'}
          >
            <select
              className="control"
              value={form.checkpointId}
              onChange={(event) => setForm((current) => ({ ...current, checkpointId: event.target.value }))}
              disabled={!form.jobId}
            >
              <option value="">Base model weights (no checkpoint)</option>
              {checkpoints.map((cp) => (
                <option key={cp.id} value={cp.id}>
                  step {cp.step} · {cp.checkpoint_type} · {cp.trigger} · {cp.verification_status} · {cp.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Evaluation name" optional>
              <input
                className="control"
                value={form.name}
                onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                placeholder="Checkpoint step 100 validation"
              />
            </Field>
            <Field label="Experiment" optional>
              <select
                className="control"
                value={form.experimentId}
                onChange={(event) => setForm((current) => ({ ...current, experimentId: event.target.value }))}
              >
                <option value="">No experiment</option>
                {experiments
                  .filter((exp) => !form.jobId || exp.project_id === sourceJob?.project_id)
                  .filter((exp) => exp.status === 'active')
                  .map((exp) => (
                    <option key={exp.id} value={exp.id}>
                      {exp.name}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label="Split">
              <select
                className="control"
                value={form.split}
                onChange={(event) => setForm((current) => ({ ...current, split: event.target.value as EvaluationSplit }))}
              >
                <option value="validation">Validation</option>
                <option value="test">Test</option>
                <option value="train">Train</option>
                <option value="all">All splits</option>
              </select>
            </Field>
            <Field label="Micro-batch size">
              <input
                className="control"
                inputMode="numeric"
                value={form.microBatchSize}
                onChange={(event) => setForm((current) => ({ ...current, microBatchSize: event.target.value }))}
              />
            </Field>
            <Field label="Max sequences" optional hint="Empty evaluates the whole split.">
              <input
                className="control"
                inputMode="numeric"
                value={form.maxSequences}
                onChange={(event) => setForm((current) => ({ ...current, maxSequences: event.target.value }))}
              />
            </Field>
            <Field label="Max runtime (minutes)">
              <input
                className="control"
                inputMode="numeric"
                value={form.maxRuntimeMinutes}
                onChange={(event) => setForm((current) => ({ ...current, maxRuntimeMinutes: event.target.value }))}
              />
            </Field>
          </div>
          {sourceJob ? (
            <p className="text-[11px] leading-4 text-faint">
              Model {sourceJob.model_name} · {sourceJob.model_version_id.slice(0, 8)} · dataset {sourceJob.dataset_name} · pipeline{' '}
              {sourceJob.pipeline_run_id.slice(0, 8)}. Evaluation runs on the worker with CPU FP32 forward passes and does not modify training jobs or checkpoints.
            </p>
          ) : null}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={creating}>
              Cancel
            </Button>
            <Button
              onClick={() => void submitCreate()}
              loading={creating}
              disabled={!sourceJob}
            >
              Queue evaluation
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
