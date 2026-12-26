import { useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Archive, ArrowLeft, Blocks, Download, Plus, RotateCcw, Trash2 } from 'lucide-react';

import { ModelTokenizerPanel } from '@/components/models/ModelTokenizerPanel';
import { VersionFormModal } from '@/components/models/VersionFormModal';
import { Alert } from '@/components/ui/Alert';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, modelsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatCompactNumber, formatDateTime, formatNumber, formatRelativeDate } from '@/lib/format';
import {
  ACTIVATION_OPTIONS,
  NORM_OPTIONS,
  PARAM_BREAKDOWN_ROWS,
  POSITIONAL_OPTIONS,
  SERIES_LABELS,
  SERIES_TONES,
  TOKENIZER_LABELS,
} from '@/lib/models';
import type { ModelDetail, ModelVersion } from '@/lib/types';

type DialogKind = 'archive' | 'restore' | 'delete' | null;

function labelFor<T extends string>(options: Array<{ value: T; label: string }>, value: T): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

function DetailSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading model">
      <div>
        <Skeleton className="h-4 w-24" />
        <div className="mt-5 flex items-center gap-3">
          <Skeleton className="h-7 w-64 max-w-[60vw]" />
          <Skeleton className="h-5 w-16" />
        </div>
        <Skeleton className="mt-3 h-3 w-40" />
      </div>
      <div className="grid grid-cols-12 gap-4">
        <div className="panel col-span-12 p-5 xl:col-span-4">
          <Skeleton className="h-4 w-24" />
          <div className="mt-5 space-y-3">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        </div>
        <div className="panel col-span-12 p-5 xl:col-span-8">
          <Skeleton className="h-4 w-32" />
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            {[0, 1, 2, 3, 4, 5].map((item) => (
              <Skeleton key={item} className="h-4 w-full" />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function PanelHeader({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
      <h2 className="text-[13px] font-medium text-ink">{title}</h2>
      {action}
    </div>
  );
}

function SpecRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-line/70 py-2.5 last:border-b-0">
      <dt className="shrink-0 text-[12px] text-faint">{label}</dt>
      <dd className="min-w-0 break-words text-right text-[12.5px] text-subtle">{children}</dd>
    </div>
  );
}

function VersionSpecs({ version }: { version: ModelVersion }) {
  const config = version.config;
  return (
    <dl className="grid gap-x-8 lg:grid-cols-2">
      <div>
        <SpecRow label="Architecture">Decoder-only Transformer</SpecRow>
        <SpecRow label="Hidden size">{formatNumber(config.hidden_size)}</SpecRow>
        <SpecRow label="Layers">{formatNumber(config.num_layers)}</SpecRow>
        <SpecRow label="Attention heads">{formatNumber(config.attention_heads)}</SpecRow>
        <SpecRow label="KV heads">
          {config.num_kv_heads === null ? 'Same as attention heads' : formatNumber(config.num_kv_heads)}
        </SpecRow>
        <SpecRow label="Feed-forward size">{formatNumber(config.feed_forward_size)}</SpecRow>
        <SpecRow label="Context length">{formatNumber(config.context_length)} tokens</SpecRow>
        <SpecRow label="Model vocabulary">{formatNumber(config.vocab_size)} tokens</SpecRow>
      </div>
      <div>
        <SpecRow label="Positional encoding">{labelFor(POSITIONAL_OPTIONS, config.positional_encoding)}</SpecRow>
        <SpecRow label="Normalization">{labelFor(NORM_OPTIONS, config.norm)}</SpecRow>
        <SpecRow label="Feed-forward activation">{labelFor(ACTIVATION_OPTIONS, config.activation)}</SpecRow>
        <SpecRow label="Tied embeddings">{config.tie_embeddings ? 'Yes' : 'No'}</SpecRow>
        <SpecRow label="Bias terms">{config.bias ? 'Yes' : 'No'}</SpecRow>
        <SpecRow label="Dropout">{config.dropout}</SpecRow>
        <SpecRow label="Tokenizer">
          {TOKENIZER_LABELS[config.tokenizer.kind]} · {formatNumber(config.tokenizer.vocab_size)} tokens
        </SpecRow>
        <SpecRow label="Registered">{formatDateTime(version.created_at)}</SpecRow>
      </div>
    </dl>
  );
}

export function ModelDetailPage() {
  const { modelId } = useParams<{ modelId: string }>();
  const navigate = useNavigate();
  const { push } = useToast();
  const [model, setModel] = useState<ModelDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ kind: 'not_found' | 'other'; message: string } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [versionOpen, setVersionOpen] = useState(false);
  const [dialog, setDialog] = useState<DialogKind>(null);
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    if (!modelId) {
      setError({ kind: 'not_found', message: 'Model not found.' });
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    modelsApi
      .get(modelId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setModel(response);
        setSelectedVersionId((previous) =>
          previous && response.versions.some((version) => version.id === previous)
            ? previous
            : (response.versions[0]?.id ?? null),
        );
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          if (caught instanceof ApiError && caught.status === 404) {
            setError({ kind: 'not_found', message: caught.message });
          } else {
            setError({
              kind: 'other',
              message: caught instanceof ApiError ? caught.message : 'The model could not be loaded. Try again.',
            });
          }
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [modelId, reloadKey]);

  const selectedVersion = model
    ? (model.versions.find((version) => version.id === selectedVersionId) ?? model.versions[0] ?? null)
    : null;

  const handleStatusChange = async () => {
    if (!model || (dialog !== 'archive' && dialog !== 'restore')) return;
    const nextStatus = dialog === 'archive' ? 'archived' : 'active';
    const updated = await modelsApi.update(model.id, { status: nextStatus });
    setModel(updated);
    setDialog(null);
    push({
      kind: 'success',
      title: nextStatus === 'archived' ? 'Model archived' : 'Model restored',
      description: model.name,
    });
  };

  const handleDelete = async () => {
    if (!model) return;
    const name = model.name;
    await modelsApi.remove(model.id);
    setDialog(null);
    push({ kind: 'success', title: 'Model deleted', description: name });
    navigate('/model-studio');
  };

  const handleExport = async () => {
    if (!model || !selectedVersion) return;
    setExporting(true);
    try {
      const exported = await modelsApi.exportVersion(model.id, selectedVersion.id);
      const blob = new Blob([JSON.stringify(exported, null, 2) + '\n'], {
        type: 'application/json',
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${model.identifier}-${selectedVersion.version}.genesis.model.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      push({
        kind: 'success',
        title: 'Configuration exported',
        description: `${model.name} · ${selectedVersion.version}`,
      });
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Export failed',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <Link
        to="/model-studio"
        className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        Model Studio
      </Link>

      {loading ? (
        <DetailSkeleton />
      ) : error?.kind === 'not_found' ? (
        <div className="panel">
          <EmptyState
            icon={Blocks}
            title="Model not found"
            description="This model does not exist or is not available in this workspace."
            action={
              <Button variant="secondary" size="sm" onClick={() => navigate('/model-studio')}>
                Back to Model Studio
              </Button>
            }
          />
        </div>
      ) : error ? (
        <ErrorState
          title="Model could not be loaded"
          message={error.message}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : model ? (
        <>
          <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0">
              <p className="eyebrow">Model Registry</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-2">
                <h1 className="break-words text-[24px] font-semibold leading-[1.2] tracking-[-0.022em] text-ink">
                  {model.name}
                </h1>
                <Badge tone={SERIES_TONES[model.series]}>{SERIES_LABELS[model.series]}</Badge>
                <StatusBadge status={model.status} />
              </div>
              <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11.5px] text-faint">
                <span>{model.identifier}</span>
                <span aria-hidden="true" className="text-line-strong">
                  /
                </span>
                <Link to={`/projects/${model.project_id}`} className="rounded transition-colors hover:text-ink">
                  {model.project_name}
                </Link>
              </p>
              {model.description ? (
                <p className="mt-3 max-w-[760px] whitespace-pre-wrap break-words text-[13px] leading-5 text-muted">
                  {model.description}
                </p>
              ) : null}
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button
                onClick={() => setVersionOpen(true)}
                disabled={model.status === 'archived'}
                title={model.status === 'archived' ? 'Restore the model before adding a version.' : undefined}
              >
                <Plus size={15} aria-hidden="true" />
                New version
              </Button>
              {model.status === 'archived' ? (
                <Button variant="secondary" onClick={() => setDialog('restore')}>
                  <RotateCcw size={14} aria-hidden="true" />
                  Restore
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => setDialog('archive')}>
                  <Archive size={14} aria-hidden="true" />
                  Archive
                </Button>
              )}
              <Button variant="dangerGhost" onClick={() => setDialog('delete')}>
                <Trash2 size={14} aria-hidden="true" />
                Delete
              </Button>
            </div>
          </header>

          <ContextHelp
            lessonIds={[
              'understanding-model-architectures',
              'creating-and-managing-model-versions',
              'understanding-model-identifiers',
              'tokenizers-and-token-counts',
            ]}
          />

          {model.status === 'archived' ? (
            <Alert variant="info">
              This model is archived. Its versions remain available. Restore it to add new versions.
            </Alert>
          ) : null}

          {model.versions.length === 0 ? (
            <section className="panel">
              <EmptyState
                icon={Blocks}
                title="No versions yet"
                description="Register the first immutable version with its Transformer architecture, context length, and tokenizer metadata."
                action={
                  <Button size="sm" onClick={() => setVersionOpen(true)} disabled={model.status === 'archived'}>
                    <Plus size={14} aria-hidden="true" />
                    New version
                  </Button>
                }
              />
            </section>
          ) : (
            <div className="grid grid-cols-12 gap-4">
              <section className="panel col-span-12 h-fit overflow-hidden xl:col-span-4" aria-label="Model versions">
                <PanelHeader
                  title={`Versions · ${model.version_count}`}
                  action={
                    <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
                      Immutable
                    </span>
                  }
                />
                <div className="divide-y divide-line">
                  {model.versions.map((version) => {
                    const active = selectedVersion?.id === version.id;
                    return (
                      <button
                        key={version.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setSelectedVersionId(version.id)}
                        className={cn(
                          'flex w-full items-center gap-3 px-5 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent',
                          active ? 'bg-accent-soft/60' : 'hover:bg-raised/40',
                        )}
                      >
                        <span
                          className={cn(
                            'h-7 w-0.5 shrink-0 rounded-full',
                            active ? 'bg-accent' : 'bg-transparent',
                          )}
                          aria-hidden="true"
                        />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center justify-between gap-2">
                            <span
                              className={cn(
                                'font-mono text-[12.5px] font-medium',
                                active ? 'text-ink' : 'text-subtle',
                              )}
                            >
                              {version.version}
                            </span>
                            <span className="font-mono text-[10.5px] text-faint" title={`${formatNumber(version.param_count)} parameters`}>
                              {formatCompactNumber(version.param_count)}
                            </span>
                          </span>
                          <span className="mt-1 block text-[11.5px] text-faint">
                            {formatRelativeDate(version.created_at)} · {formatNumber(version.param_count)} parameters
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>

              {selectedVersion ? (
                <div className="col-span-12 space-y-4 xl:col-span-8">
                  <section className="panel overflow-hidden" aria-labelledby="version-spec-heading">
                    <PanelHeader
                      title="Version configuration"
                      action={
                        <Button variant="secondary" size="sm" onClick={() => void handleExport()} loading={exporting}>
                          <Download size={14} aria-hidden="true" />
                          Export JSON
                        </Button>
                      }
                    />
                    <div className="px-5 py-4">
                      <div className="mb-3 flex flex-wrap items-center gap-2.5">
                        <h3 id="version-spec-heading" className="font-mono text-[14px] font-medium text-ink">
                          {selectedVersion.version}
                        </h3>
                        <Badge tone="outline">Decoder-only Transformer</Badge>
                        <span className="text-[11.5px] text-faint">
                          Registered {formatDateTime(selectedVersion.created_at)}
                        </span>
                      </div>
                      <VersionSpecs version={selectedVersion} />
                      <p className="mt-3 text-[11.5px] leading-5 text-faint">
                        Tokenizer metadata defines the expected tokenizer kind and vocabulary size. Link a ready tokenizer version below to validate algorithm and vocabulary compatibility; tokenizer files are managed in Tokenizers.
                      </p>
                    </div>
                  </section>

                  <section className="panel overflow-hidden" aria-labelledby="param-heading">
                    <PanelHeader
                      title="Parameter estimate"
                      action={<Badge tone="outline">Computed from config</Badge>}
                    />
                    <div className="px-5 py-4">
                      <div className="flex flex-wrap items-end justify-between gap-3">
                        <div>
                          <p className="font-mono text-[27px] font-medium leading-none tracking-[-0.03em] text-ink">
                            {formatCompactNumber(selectedVersion.param_breakdown.total)}
                          </p>
                          <p className="mt-2 font-mono text-[11px] text-faint">
                            {formatNumber(selectedVersion.param_breakdown.total)} parameters
                          </p>
                        </div>
                        <p className="max-w-[360px] text-[11.5px] leading-5 text-faint">
                          Direct count for the stored configuration. This is an architecture estimate, not a trained model. No weights are created in this build.
                        </p>
                      </div>

                      <div className="mt-5 overflow-x-auto">
                        <table className="w-full min-w-[420px] border-collapse text-left">
                          <thead>
                            <tr className="border-b border-line">
                              <th scope="col" className="pb-2 pr-3 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                                Component
                              </th>
                              <th scope="col" className="pb-2 pr-3 text-right font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                                Count
                              </th>
                              <th scope="col" className="pb-2 text-right font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                                Share
                              </th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line/70">
                            {PARAM_BREAKDOWN_ROWS.map((row) => {
                              const value = selectedVersion.param_breakdown[row.key];
                              const share =
                                selectedVersion.param_breakdown.total > 0
                                  ? (value / selectedVersion.param_breakdown.total) * 100
                                  : 0;
                              return (
                                <tr key={row.key}>
                                  <td className="py-2 pr-3 text-[12.5px] text-subtle">{row.label}</td>
                                  <td className="py-2 pr-3 text-right font-mono text-[11.5px] text-subtle">
                                    {formatNumber(value)}
                                  </td>
                                  <td className="py-2 text-right font-mono text-[11px] text-faint">
                                    {share.toFixed(1)}%
                                  </td>
                                </tr>
                              );
                            })}
                            <tr className="border-t border-line-strong">
                              <td className="py-2.5 pr-3 text-[12.5px] font-medium text-ink">Total</td>
                              <td className="py-2.5 pr-3 text-right font-mono text-[11.5px] font-medium text-ink">
                                {formatNumber(selectedVersion.param_breakdown.total)}
                              </td>
                              <td className="py-2.5 text-right font-mono text-[11px] text-faint">100%</td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                      <p className="mt-3 text-[11.5px] leading-5 text-faint">
                        {labelFor(ACTIVATION_OPTIONS, selectedVersion.config.activation)} feed-forward ·{' '}
                        {selectedVersion.config.tie_embeddings ? 'tied embeddings' : 'untied embeddings'} ·{' '}
                        {selectedVersion.config.bias ? 'bias enabled' : 'no bias'} ·{' '}
                        {labelFor(NORM_OPTIONS, selectedVersion.config.norm)} ·{' '}
                        {labelFor(POSITIONAL_OPTIONS, selectedVersion.config.positional_encoding)}.
                      </p>
                    </div>
                  </section>

                  <ModelTokenizerPanel
                    key={`tokenizer-${selectedVersion.id}-${selectedVersion.tokenizer_id ?? 'none'}`}
                    model={model}
                    version={selectedVersion}
                    onUpdated={() => setReloadKey((key) => key + 1)}
                  />
                </div>
              ) : null}
            </div>
          )}

          <VersionFormModal
            open={versionOpen}
            model={model}
            onClose={() => setVersionOpen(false)}
            onSaved={(version) => {
              setVersionOpen(false);
              setSelectedVersionId(version.id);
              push({
                kind: 'success',
                title: 'Version registered',
                description: `${model.name} · ${version.version} · ${formatCompactNumber(version.param_count)} parameters`,
              });
              setReloadKey((key) => key + 1);
            }}
          />

          <ConfirmDialog
            open={dialog === 'archive' || dialog === 'restore'}
            title={dialog === 'restore' ? 'Restore this model?' : 'Archive this model?'}
            description={
              dialog === 'restore'
                ? 'The model becomes active again. Existing versions stay unchanged.'
                : 'Archived models stay in the registry and keep their versions. You can restore this model at any time.'
            }
            confirmLabel={dialog === 'restore' ? 'Restore model' : 'Archive model'}
            variant="primary"
            onConfirm={handleStatusChange}
            onClose={() => setDialog(null)}
          />

          <ConfirmDialog
            open={dialog === 'delete'}
            title="Delete this model?"
            description="This permanently deletes the model and its version definitions. Datasets and source files are not affected. This action cannot be undone."
            confirmLabel="Delete model"
            variant="danger"
            requireText={{
              value: model.identifier,
              label: `Type ${model.identifier} to confirm`,
            }}
            onConfirm={handleDelete}
            onClose={() => setDialog(null)}
          />
        </>
      ) : null}
    </div>
  );
}
