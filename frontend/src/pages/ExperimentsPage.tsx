import { useCallback, useEffect, useState } from 'react';
import { Archive, FlaskConical, Plus, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';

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
import { ApiError, experimentsApi, projectsApi, trainingApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import { STRATEGY_LABELS, formatLoss } from '@/lib/training';
import type {
  Experiment,
  ExperimentCompareResponse,
  ExperimentDetail,
  Project,
  TrainingJob,
} from '@/lib/types';

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return `${caught.message} (${caught.code})`;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function metricNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function lossText(value: number | null): string {
  return formatLoss(value);
}

export default function ExperimentsPage() {
  const { push } = useToast();
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [jobs, setJobs] = useState<TrainingJob[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ExperimentDetail | null>(null);
  const [comparison, setComparison] = useState<ExperimentCompareResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState({ project_id: '', name: '', description: '' });
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [attachJobId, setAttachJobId] = useState('');
  const [deleteTarget, setDeleteTarget] = useState<Experiment | null>(null);
  const [tick, setTick] = useState(0);

  const load = useCallback(async (signal?: AbortSignal, quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const [expPage, projectPage, jobPage] = await Promise.all([
        experimentsApi.list({ limit: 100, signal }),
        projectsApi.list({ limit: 100, signal }),
        trainingApi.listJobs({ limit: 100, signal }),
      ]);
      setExperiments(expPage.items);
      setTotal(expPage.total);
      setProjects(projectPage.items);
      setJobs(jobPage.items);
      setError(null);
      setSelectedId((current) => {
        if (current && expPage.items.some((item) => item.id === current)) return current;
        return expPage.items[0]?.id ?? null;
      });
      setForm((current) =>
        current.project_id || projectPage.items.length === 0
          ? current
          : { ...current, project_id: projectPage.items[0].id },
      );
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setError(friendly(caught, 'Could not load experiments.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => void load(undefined, true), 6000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load, tick]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setComparison(null);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setDetailLoading(true);
    Promise.all([
      experimentsApi.get(selectedId, controller.signal),
      experimentsApi.compare(selectedId, controller.signal),
    ])
      .then(([expDetail, compareData]) => {
        if (!active) return;
        setDetail(expDetail);
        setComparison(compareData);
      })
      .catch((caught) => {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) return;
        push({ kind: 'error', title: friendly(caught, 'Could not load experiment details.') });
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [selectedId, tick, load, push]);

  const refresh = () => setTick((value) => value + 1);

  const submitCreate = async () => {
    setFormError(null);
    if (!form.project_id) {
      setFormError('Choose a project for the experiment.');
      return;
    }
    setCreating(true);
    try {
      const created = await experimentsApi.create({
        project_id: form.project_id,
        name: form.name.trim(),
        description: form.description.trim(),
      });
      setModalOpen(false);
      setForm((current) => ({ ...current, name: '', description: '' }));
      setSelectedId(created.id);
      push({ kind: 'success', title: `Experiment “${created.name}” created.` });
      refresh();
    } catch (caught) {
      setFormError(friendly(caught, 'Could not create the experiment.'));
    } finally {
      setCreating(false);
    }
  };

  const runAction = async (key: string, work: () => Promise<unknown>, success: string) => {
    setActionBusy(key);
    try {
      await work();
      push({ kind: 'success', title: success });
      refresh();
    } catch (caught) {
      push({ kind: 'error', title: friendly(caught, 'Experiment action failed.') });
    } finally {
      setActionBusy(null);
    }
  };

  const attachRun = async () => {
    if (!detail || !attachJobId) return;
    setActionBusy('attach');
    try {
      const updated = await experimentsApi.attachRun(detail.id, attachJobId);
      setDetail(updated);
      setAttachJobId('');
      push({ kind: 'success', title: 'Training run attached to the experiment.' });
      refresh();
    } catch (caught) {
      push({ kind: 'error', title: friendly(caught, 'Could not attach the training run.') });
    } finally {
      setActionBusy(null);
    }
  };

  const attachableJobs = jobs.filter((job) => job.experiment_id !== detail?.id);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operate · M6 Experiments"
        title="Experiments"
        description="Group related training runs and evaluations, compare real configurations and measured metrics, and open the checkpoints and artifacts behind them."
        actions={
          <>
            <Button variant="secondary" onClick={refresh} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setModalOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              New experiment
            </Button>
          </>
        }
      />

      {error ? <Alert variant="error">{error}</Alert> : null}

      <section className="panel overflow-hidden" aria-label="Experiments">
        {loading && experiments.length === 0 ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : experiments.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title="No experiments yet"
            description="Create an experiment to group training runs and evaluation runs in one project. Runs keep their own jobs, checkpoints, and metrics; the experiment only references them."
            action={
              <Button onClick={() => setModalOpen(true)}>
                <Plus size={15} aria-hidden="true" />
                New experiment
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-left">
              <caption className="sr-only">Owner-scoped experiments</caption>
              <thead>
                <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Experiment</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Project</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Runs</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Evaluations</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Checkpoints</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {experiments.map((experiment) => (
                  <tr
                    key={experiment.id}
                    className={
                      experiment.id === selectedId
                        ? 'cursor-pointer bg-raised/70'
                        : 'cursor-pointer transition-colors hover:bg-raised/35'
                    }
                    onClick={() => setSelectedId(experiment.id)}
                  >
                    <td className="px-4 py-3 sm:px-5">
                      <button
                        type="button"
                        onClick={() => setSelectedId(experiment.id)}
                        className="block max-w-[280px] truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright"
                      >
                        {experiment.name}
                      </button>
                      {experiment.description ? (
                        <p className="mt-0.5 max-w-[320px] truncate text-[11px] text-faint">{experiment.description}</p>
                      ) : null}
                    </td>
                    <td className="px-3 py-3 text-[11.5px] text-subtle">{experiment.project_name}</td>
                    <td className="px-3 py-3">
                      <Badge tone={experiment.status === 'active' ? 'success' : 'neutral'} dot>
                        {experiment.status}
                      </Badge>
                    </td>
                    <td className="px-3 py-3 font-mono text-[11.5px] text-subtle">{experiment.training_run_count}</td>
                    <td className="px-3 py-3 font-mono text-[11.5px] text-subtle">{experiment.evaluation_run_count}</td>
                    <td className="px-3 py-3 font-mono text-[11.5px] text-subtle">{experiment.checkpoint_count}</td>
                    <td className="px-3 py-3 font-mono text-[10.5px] text-faint">{formatDateTime(experiment.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="border-t border-line px-4 py-2.5 text-[11px] text-faint sm:px-5">
          {total} experiment{total === 1 ? '' : 's'} · model, dataset, and checkpoint artifacts stay in their own registries.
        </div>
      </section>

      {selectedId ? (
        <section className="space-y-4" aria-label="Experiment detail">
          {detailLoading && !detail ? (
            <div className="panel p-4">
              <Skeleton className="h-40 w-full" />
            </div>
          ) : detail ? (
            <>
              <div className="panel p-4 sm:p-5">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="eyebrow">Experiment</p>
                    <h2 className="mt-1 text-[16px] font-semibold tracking-[-0.01em] text-ink">{detail.name}</h2>
                    <p className="mt-1 text-[12px] text-muted">
                      {detail.project_name} · {detail.description || 'No description.'}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <Badge tone={detail.status === 'active' ? 'success' : 'neutral'} dot>{detail.status}</Badge>
                      <Badge tone="outline">{detail.training_run_count} training runs</Badge>
                      <Badge tone="outline">{detail.evaluation_run_count} evaluations</Badge>
                      <Badge tone="outline">{detail.checkpoint_count} checkpoints</Badge>
                    </div>
                    <p className="mt-1.5 font-mono text-[10px] text-faint">
                      id {detail.id} · created {formatDateTime(detail.created_at)} · updated {formatDateTime(detail.updated_at)}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    {detail.status === 'active' ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={actionBusy === 'archive'}
                        onClick={() =>
                          void runAction(
                            'archive',
                            () => experimentsApi.update(detail.id, { status: 'archived' }),
                            'Experiment archived.',
                          )
                        }
                      >
                        <Archive size={12} aria-hidden="true" />
                        Archive
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={actionBusy === 'restore'}
                        onClick={() =>
                          void runAction(
                            'restore',
                            () => experimentsApi.update(detail.id, { status: 'active' }),
                            'Experiment restored.',
                          )
                        }
                      >
                        <RotateCcw size={12} aria-hidden="true" />
                        Restore
                      </Button>
                    )}
                    <Button size="sm" variant="dangerGhost" onClick={() => setDeleteTarget(detail)}>
                      <Trash2 size={12} aria-hidden="true" />
                      Delete
                    </Button>
                  </div>
                </div>

                <div className="mt-4 border-t border-line pt-3.5">
                  <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Attach an existing training run</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <select
                      className="control max-w-[440px]"
                      value={attachJobId}
                      onChange={(event) => setAttachJobId(event.target.value)}
                      aria-label="Training job to attach"
                    >
                      <option value="">Select a training job…</option>
                      {attachableJobs.map((job) => (
                        <option key={job.id} value={job.id}>
                          {job.model_name} · {job.model_version} · {job.status} · step {job.current_step}/{job.max_steps} · {job.id.slice(0, 8)}
                        </option>
                      ))}
                    </select>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={!attachJobId}
                      loading={actionBusy === 'attach'}
                      onClick={() => void attachRun()}
                    >
                      Attach run
                    </Button>
                  </div>
                  {detail.status === 'archived' ? (
                    <p className="mt-1.5 text-[11px] text-warning-bright">Restore the experiment before attaching runs.</p>
                  ) : null}
                </div>
              </div>

              <div className="panel overflow-hidden">
                <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 sm:px-5">
                  <h3 className="text-[13px] font-medium text-ink">Training run comparison</h3>
                  <span className="font-mono text-[10px] text-faint">
                    {detail.comparisons.length} run{detail.comparisons.length === 1 ? '' : 's'} · metrics are measured values from each job
                  </span>
                </div>
                {detail.comparisons.length === 0 ? (
                  <p className="border-t border-line px-4 py-4 text-[12px] text-faint sm:px-5">
                    No training runs in this experiment yet. Create a job with this experiment selected or attach an existing run above.
                  </p>
                ) : (
                  <div className="overflow-x-auto border-t border-line">
                    <table className="w-full min-w-[1080px] border-collapse text-left">
                      <caption className="sr-only">Training runs in this experiment</caption>
                      <thead>
                        <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                          <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Run</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Strategy / priority</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Steps</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Train loss</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Validation loss</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Tokens</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Device / precision</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Checkpoints</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Config hash</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {detail.comparisons.map((row) => (
                          <tr key={row.training_job_id}>
                            <td className="px-4 py-3 sm:px-5">
                              <p className="text-[12px] font-medium text-ink">{row.model_name} · {row.model_version}</p>
                              <p className="mt-0.5 font-mono text-[10px] text-faint">job {row.training_job_id.slice(0, 8)} · {row.strategy}</p>
                              {row.resumed_from_checkpoint_id ? (
                                <Badge tone="accent" className="mt-1">resumed</Badge>
                              ) : null}
                            </td>
                            <td className="px-3 py-3 text-[11px] text-subtle">
                              {STRATEGY_LABELS[row.strategy] ?? row.strategy}
                              <p className="font-mono text-[10px] text-faint">{row.priority} priority</p>
                            </td>
                            <td className="px-3 py-3">
                              <Badge tone={row.status === 'completed' ? 'success' : row.status === 'failed' ? 'danger' : 'outline'}>
                                {row.status}
                              </Badge>
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">{row.current_step}/{row.max_steps}</td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">{lossText(row.train_loss)}</td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">{lossText(row.validation_loss)}</td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">{formatNumber(row.tokens_processed)}</td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                              {row.device_used ?? '—'} / {row.precision_used ?? '—'}
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                              {row.checkpoint_count}
                              {row.latest_checkpoint_id ? (
                                <p className="text-[10px] text-faint">latest {row.latest_checkpoint_id.slice(0, 8)}</p>
                              ) : null}
                            </td>
                            <td className="px-3 py-3 font-mono text-[10px] text-faint">{row.config_hash.slice(0, 12)}…</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="panel overflow-hidden">
                <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 sm:px-5">
                  <h3 className="text-[13px] font-medium text-ink">Evaluation runs</h3>
                  <span className="font-mono text-[10px] text-faint">
                    {detail.evaluations.length} evaluation{detail.evaluations.length === 1 ? '' : 's'}
                  </span>
                </div>
                {detail.evaluations.length === 0 ? (
                  <p className="border-t border-line px-4 py-4 text-[12px] text-faint sm:px-5">
                    No evaluations in this experiment yet. Open the Evaluations page to measure a checkpoint or base model on a stored dataset split.
                  </p>
                ) : (
                  <div className="overflow-x-auto border-t border-line">
                    <table className="w-full min-w-[820px] border-collapse text-left">
                      <caption className="sr-only">Evaluations in this experiment</caption>
                      <thead>
                        <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                          <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Evaluation</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Split</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Checkpoint</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Loss</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Perplexity</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Sequences</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {detail.evaluations.map((row) => (
                          <tr key={row.evaluation_run_id}>
                            <td className="px-4 py-3 sm:px-5">
                              <p className="text-[12px] font-medium text-ink">{row.name}</p>
                              <p className="mt-0.5 font-mono text-[10px] text-faint">{row.evaluation_run_id.slice(0, 8)}</p>
                            </td>
                            <td className="px-3 py-3 text-[11px] text-subtle">{row.split}</td>
                            <td className="px-3 py-3">
                              <Badge tone={row.status === 'completed' ? 'success' : row.status === 'failed' ? 'danger' : 'outline'}>
                                {row.status}
                              </Badge>
                            </td>
                            <td className="px-3 py-3 font-mono text-[10.5px] text-subtle">
                              {row.checkpoint_id ? row.checkpoint_id.slice(0, 8) : 'base weights'}
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                              {lossText(metricNumber(row.metrics?.loss))}
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                              {lossText(metricNumber(row.metrics?.perplexity))}
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                              {metricNumber(row.metrics?.sequences_evaluated) !== null
                                ? formatNumber(metricNumber(row.metrics?.sequences_evaluated) ?? 0)
                                : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {comparison ? (
                  <p className="border-t border-line px-4 py-2.5 text-[11px] text-faint sm:px-5">
                    Comparison API metric keys: {comparison.metric_keys.join(', ') || 'none recorded'}.
                  </p>
                ) : null}
              </div>
            </>
          ) : null}
        </section>
      ) : null}

      <Modal
        open={modalOpen}
        onClose={() => {
          if (!creating) setModalOpen(false);
        }}
        title="New experiment"
        description="An experiment groups related training runs and evaluations. It does not duplicate models, datasets, or checkpoints."
      >
        <div className="space-y-4">
          {formError ? <Alert variant="error">{formError}</Alert> : null}
          <Field label="Project">
            <select
              className="control"
              value={form.project_id}
              onChange={(event) => setForm((current) => ({ ...current, project_id: event.target.value }))}
            >
              <option value="">Select a project…</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Experiment name" hint="Unique inside the selected project.">
            <input
              className="control"
              value={form.name}
              onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
              placeholder="Baseline CPU runs"
            />
          </Field>
          <Field label="Description" optional>
            <textarea
              className="control h-20 py-2"
              value={form.description}
              onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
              placeholder="What are these runs comparing?"
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={creating}>
              Cancel
            </Button>
            <Button
              onClick={() => void submitCreate()}
              loading={creating}
              disabled={!form.project_id || form.name.trim().length === 0}
            >
              Create experiment
            </Button>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete experiment?"
        description={
          deleteTarget
            ? `Delete “${deleteTarget.name}”? Training jobs and evaluations stay, but they are no longer grouped by this experiment.`
            : ''
        }
        confirmLabel="Delete experiment"
        variant="danger"
        onClose={() => setDeleteTarget(null)}
        onConfirm={async () => {
          if (!deleteTarget) return;
          const target = deleteTarget;
          await runAction('delete', () => experimentsApi.remove(target.id), 'Experiment deleted.');
          setDeleteTarget(null);
          setSelectedId(null);
        }}
      />
    </div>
  );
}
