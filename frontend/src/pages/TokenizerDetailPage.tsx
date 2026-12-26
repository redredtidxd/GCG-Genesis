import { useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Braces, Download, Trash2 } from 'lucide-react';

import { TokenizerInspector } from '@/components/tokenizers/TokenizerInspector';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { useToast } from '@/context/ToastContext';
import { ApiError, tokenizersApi } from '@/lib/api';
import { formatBytes, formatDateTime, formatNumber, formatRelativeDate } from '@/lib/format';
import {
  ALGORITHM_LABELS,
  DECODER_LABELS,
  NORMALIZER_LABELS,
  PRE_TOKENIZER_LABELS,
  SOURCE_LABELS,
  TOKENIZATION_STATUS_LABELS,
  TOKENIZATION_STATUS_TONES,
  TOKENIZER_STATUS_LABELS,
  TOKENIZER_STATUS_TONES,
  componentLabel,
  componentType,
} from '@/lib/tokenizers';
import type { TokenizerDetail } from '@/lib/types';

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

function DetailSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading tokenizer">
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

function stringValue(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null;
}

function numberValue(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function ProvenancePanel({ tokenizer }: { tokenizer: TokenizerDetail }) {
  const provenance = tokenizer.source_provenance;
  const trainingResult =
    provenance.training_result && typeof provenance.training_result === 'object'
      ? (provenance.training_result as Record<string, unknown>)
      : null;
  const knownProfile =
    provenance.known_profile && typeof provenance.known_profile === 'object'
      ? (provenance.known_profile as Record<string, unknown>)
      : null;
  const unverified = Array.isArray(provenance.unverified)
    ? provenance.unverified.filter((item): item is string => typeof item === 'string')
    : [];
  const warnings = Array.isArray(provenance.warnings)
    ? provenance.warnings.filter((item): item is string => typeof item === 'string')
    : [];

  return (
    <section className="panel overflow-hidden" aria-labelledby="provenance-heading">
      <PanelHeader title="Source and provenance" action={<Badge tone={tokenizer.source === 'trained' ? 'accent' : 'neutral'}>{SOURCE_LABELS[tokenizer.source]}</Badge>} />
      <div className="space-y-3 px-5 py-4">
        <dl className="grid gap-x-8 lg:grid-cols-2">
          <div>
            <SpecRow label="Origin">{stringValue(provenance.origin) === 'imported' ? 'Imported artifact' : 'Trained in Genesis'}</SpecRow>
            {tokenizer.source === 'trained' ? (
              <>
                <SpecRow label="Engine">
                  {stringValue(provenance.engine) ?? 'Hugging Face tokenizers'}
                  {stringValue(provenance.engine_version) ? ` · ${stringValue(provenance.engine_version)}` : ''}
                </SpecRow>
                <SpecRow label="Requested vocabulary">{formatNumber(tokenizer.vocab_size)}</SpecRow>
                <SpecRow label="Actual vocabulary">
                  {tokenizer.actual_vocab_size !== null ? formatNumber(tokenizer.actual_vocab_size) : 'Unavailable'}
                </SpecRow>
                <SpecRow label="Corpus documents">
                  {trainingResult && numberValue(trainingResult.corpus_documents) !== null
                    ? formatNumber(numberValue(trainingResult.corpus_documents) as number)
                    : 'Unavailable'}
                </SpecRow>
              </>
            ) : (
              <>
                <SpecRow label="Original filename">{stringValue(provenance.original_filename) ?? 'Unknown'}</SpecRow>
                <SpecRow label="Original bytes preserved">{provenance.preserved_unchanged === true ? 'Yes — unchanged' : 'Not recorded'}</SpecRow>
                <SpecRow label="Source SHA-256">
                  <span className="break-all font-mono text-[10.5px]">{stringValue(provenance.source_sha256) ?? 'Unavailable'}</span>
                </SpecRow>
                <SpecRow label="Engine">
                  {stringValue(provenance.engine) ?? 'Hugging Face tokenizers'}
                  {stringValue(provenance.engine_version) ? ` · ${stringValue(provenance.engine_version)}` : ''}
                </SpecRow>
                {stringValue(provenance.profile) ? (
                  <SpecRow label="Compatibility profile">{stringValue(provenance.profile)}</SpecRow>
                ) : null}
                {knownProfile ? (
                  <SpecRow label="Known profile">
                    {stringValue(knownProfile.algorithm)?.toUpperCase() ?? 'BPE'} · {formatNumber(numberValue(knownProfile.vocab_size) ?? 0)} tokens
                  </SpecRow>
                ) : null}
                {provenance.profile ? (
                  <SpecRow label="Compatibility verified">
                    {provenance.compatibility_verified === true ? 'Verified against authorized source' : 'Unverified'}
                  </SpecRow>
                ) : null}
              </>
            )}
          </div>
          <div>
            <SpecRow label="Training notes">{stringValue(tokenizer.training_config.notes) ?? 'None'}</SpecRow>
            <SpecRow label="Algorithm">{ALGORITHM_LABELS[tokenizer.algorithm]}</SpecRow>
            <SpecRow label="Created">{formatDateTime(tokenizer.created_at)}</SpecRow>
            <SpecRow label="Updated">{formatDateTime(tokenizer.updated_at)}</SpecRow>
            <SpecRow label="Normalization">{componentLabel(tokenizer.normalization, NORMALIZER_LABELS)}</SpecRow>
            <SpecRow label="Pre-tokenization">{componentLabel(tokenizer.pre_tokenization, PRE_TOKENIZER_LABELS)}</SpecRow>
            <SpecRow label="Decoder">{componentLabel(tokenizer.decoder, DECODER_LABELS)}</SpecRow>
          </div>
        </dl>

        {warnings.length > 0 ? (
          <Alert variant="warning">
            <ul className="list-disc space-y-1 pl-4">
              {warnings.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        {unverified.length > 0 ? (
          <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
            <p className="eyebrow">Unverified items</p>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[12px] leading-5 text-muted">
              {unverified.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <details className="rounded-md border border-line bg-canvas px-3.5 py-2.5">
          <summary className="cursor-pointer text-[12px] font-medium text-subtle">Raw training configuration and provenance</summary>
          <pre className="mt-2 max-h-[260px] overflow-auto whitespace-pre-wrap break-words font-mono text-[10.5px] leading-4 text-muted">
            {JSON.stringify({ training_config: tokenizer.training_config, source_provenance: tokenizer.source_provenance }, null, 2)}
          </pre>
        </details>
      </div>
    </section>
  );
}

export function TokenizerDetailPage() {
  const { tokenizerId } = useParams<{ tokenizerId: string }>();
  const navigate = useNavigate();
  const { push } = useToast();
  const [tokenizer, setTokenizer] = useState<TokenizerDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ kind: 'not_found' | 'other'; message: string } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  useEffect(() => {
    if (!tokenizerId) {
      setError({ kind: 'not_found', message: 'Tokenizer not found.' });
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    tokenizersApi
      .get(tokenizerId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setTokenizer(response);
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
              message: caught instanceof ApiError ? caught.message : 'The tokenizer could not be loaded. Try again.',
            });
          }
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [tokenizerId, reloadKey]);

  const busy = tokenizer?.status === 'queued' || tokenizer?.status === 'training';
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => setReloadKey((key) => key + 1), 1500);
    return () => window.clearInterval(timer);
  }, [busy]);

  const handleExport = async () => {
    if (!tokenizer) return;
    setExporting(true);
    try {
      const exported = await tokenizersApi.export(tokenizer.id);
      const url = URL.createObjectURL(exported.blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = exported.filename || `${tokenizer.identifier}-${tokenizer.version}.tokenizer.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      push({
        kind: 'success',
        title: 'Tokenizer exported',
        description: `SHA-256 ${exported.sha256 ? `${exported.sha256.slice(0, 16)}…` : tokenizer.artifact_sha256?.slice(0, 16) ?? ''}`,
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

  const handleDelete = async () => {
    if (!tokenizer) return;
    const label = `${tokenizer.name} ${tokenizer.version}`;
    await tokenizersApi.remove(tokenizer.id);
    setDeleteOpen(false);
    push({ kind: 'success', title: 'Tokenizer deleted', description: label });
    navigate('/tokenizers');
  };

  const ready = tokenizer?.status === 'ready';

  return (
    <div className="space-y-6">
      <Link
        to="/tokenizers"
        className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        Tokenizers
      </Link>

      {loading && !tokenizer ? (
        <DetailSkeleton />
      ) : error?.kind === 'not_found' ? (
        <div className="panel">
          <EmptyState
            icon={Braces}
            title="Tokenizer not found"
            description="This tokenizer version does not exist or is not available in this workspace."
            action={
              <Button variant="secondary" size="sm" onClick={() => navigate('/tokenizers')}>
                Back to Tokenizers
              </Button>
            }
          />
        </div>
      ) : error ? (
        <ErrorState
          title="Tokenizer could not be loaded"
          message={error.message}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : tokenizer ? (
        <>
          <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0">
              <p className="eyebrow">Tokenizer Manager</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-2">
                <h1 className="break-words text-[24px] font-semibold leading-[1.2] tracking-[-0.022em] text-ink">
                  {tokenizer.name}
                </h1>
                <Badge tone="outline">{tokenizer.version}</Badge>
                <Badge tone="accent">{ALGORITHM_LABELS[tokenizer.algorithm]}</Badge>
                <Badge tone={TOKENIZER_STATUS_TONES[tokenizer.status]} dot>
                  {TOKENIZER_STATUS_LABELS[tokenizer.status]}
                </Badge>
              </div>
              <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11.5px] text-faint">
                <span>{tokenizer.identifier}</span>
                <span aria-hidden="true" className="text-line-strong">
                  /
                </span>
                <Link to={`/projects/${tokenizer.project_id}`} className="rounded transition-colors hover:text-ink">
                  {tokenizer.project_name}
                </Link>
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button variant="secondary" onClick={() => void handleExport()} loading={exporting} disabled={!ready}>
                <Download size={14} aria-hidden="true" />
                Export tokenizer.json
              </Button>
              <Button variant="dangerGhost" onClick={() => setDeleteOpen(true)} disabled={busy}>
                <Trash2 size={14} aria-hidden="true" />
                Delete
              </Button>
            </div>
          </header>

          <ContextHelp lessonIds={['tokenizers-and-token-counts']} />

          {busy ? (
            <Alert variant="info">
              This {tokenizer.source === 'trained' ? 'training job' : 'operation'} is running as a background job. This page refreshes automatically when the tokenizer version becomes ready.
            </Alert>
          ) : null}
          {tokenizer.status === 'failed' ? (
            <Alert variant="error">
              Tokenizer {tokenizer.source === 'trained' ? 'training' : 'processing'} failed
              {tokenizer.error_message ? `: ${tokenizer.error_message}` : '.'}
              {tokenizer.error_code ? ` (${tokenizer.error_code})` : ''}
            </Alert>
          ) : null}
          {ready && tokenizer.artifact_checksum_valid === false ? (
            <Alert variant="error">
              The stored artifact checksum does not match. Export and inspection are blocked until the artifact is repaired or the version is replaced.
            </Alert>
          ) : null}

          <div className="grid grid-cols-12 gap-4">
            <section className="panel col-span-12 h-fit overflow-hidden xl:col-span-4" aria-label="Version history">
              <PanelHeader
                title={`Version history · ${tokenizer.version_history.length}`}
                action={<span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Immutable</span>}
              />
              <div className="divide-y divide-line">
                {tokenizer.version_history.map((item) => {
                  const active = item.id === tokenizer.id;
                  return (
                    <Link
                      key={item.id}
                      to={`/tokenizers/${item.id}`}
                      aria-current={active ? 'page' : undefined}
                      className={`flex w-full items-center gap-3 px-5 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${
                        active ? 'bg-accent-soft' : 'hover:bg-raised/40'
                      }`}
                    >
                      <span className={`h-9 w-0.5 shrink-0 rounded-full ${active ? 'bg-accent' : 'bg-transparent'}`} aria-hidden="true" />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center justify-between gap-2">
                          <span className={`font-mono text-[12.5px] font-medium ${active ? 'text-ink' : 'text-subtle'}`}>
                            {item.version}
                          </span>
                          <Badge tone={TOKENIZER_STATUS_TONES[item.status]}>{TOKENIZER_STATUS_LABELS[item.status]}</Badge>
                        </span>
                        <span className="mt-1 block text-[11.5px] text-faint">
                          {item.actual_vocab_size !== null ? `${formatNumber(item.actual_vocab_size)} tokens` : 'Vocabulary pending'} · {SOURCE_LABELS[item.source]} · {formatRelativeDate(item.created_at)}
                        </span>
                      </span>
                    </Link>
                  );
                })}
              </div>
            </section>

            <div className="col-span-12 space-y-4 xl:col-span-8">
              <section className="panel overflow-hidden" aria-labelledby="tokenizer-overview-heading">
                <PanelHeader
                  title="Tokenizer overview"
                  action={<Badge tone="outline">{SOURCE_LABELS[tokenizer.source]}</Badge>}
                />
                <div className="px-5 py-4">
                  <h3 id="tokenizer-overview-heading" className="sr-only">
                    Tokenizer overview
                  </h3>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
                      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">Actual vocabulary</p>
                      <p className="mt-1.5 font-mono text-[19px] font-medium leading-tight tracking-[-0.02em] text-ink">
                        {tokenizer.actual_vocab_size !== null ? formatNumber(tokenizer.actual_vocab_size) : 'Pending'}
                      </p>
                      <p className="mt-1.5 text-[11px] leading-4 text-faint">Requested: {formatNumber(tokenizer.vocab_size)}</p>
                    </div>
                    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
                      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">Algorithm</p>
                      <p className="mt-1.5 font-mono text-[19px] font-medium leading-tight tracking-[-0.02em] text-ink">
                        {ALGORITHM_LABELS[tokenizer.algorithm]}
                      </p>
                      <p className="mt-1.5 text-[11px] leading-4 text-faint">Hugging Face tokenizers</p>
                    </div>
                    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
                      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">Special tokens</p>
                      <p className="mt-1.5 font-mono text-[19px] font-medium leading-tight tracking-[-0.02em] text-ink">
                        {formatNumber(tokenizer.special_tokens.length)}
                      </p>
                      <p className="mt-1.5 text-[11px] leading-4 text-faint">Stored with the version</p>
                    </div>
                    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
                      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">Artifact size</p>
                      <p className="mt-1.5 font-mono text-[19px] font-medium leading-tight tracking-[-0.02em] text-ink">
                        {tokenizer.artifact_size_bytes !== null ? formatBytes(tokenizer.artifact_size_bytes) : 'None'}
                      </p>
                      <p className="mt-1.5 text-[11px] leading-4 text-faint">tokenizer.json</p>
                    </div>
                  </div>

                  <dl className="mt-4 grid gap-x-8 lg:grid-cols-2">
                    <div>
                      <SpecRow label="Algorithm">{ALGORITHM_LABELS[tokenizer.algorithm]}</SpecRow>
                      <SpecRow label="Requested vocabulary size">{formatNumber(tokenizer.vocab_size)}</SpecRow>
                      <SpecRow label="Actual vocabulary size">
                        {tokenizer.actual_vocab_size !== null ? formatNumber(tokenizer.actual_vocab_size) : 'Unavailable'}
                      </SpecRow>
                      <SpecRow label="Normalization">
                        {componentLabel(tokenizer.normalization, NORMALIZER_LABELS)}
                        {componentType(tokenizer.normalization) !== 'none' && tokenizer.source === 'imported' ? (
                          <span className="ml-1.5 font-mono text-[10.5px] text-faint">
                            {JSON.stringify(tokenizer.normalization)}
                          </span>
                        ) : null}
                      </SpecRow>
                      <SpecRow label="Pre-tokenization">
                        {componentLabel(tokenizer.pre_tokenization, PRE_TOKENIZER_LABELS)}
                        {tokenizer.source === 'imported' && Object.keys(tokenizer.pre_tokenization).length > 1 ? (
                          <span className="ml-1.5 font-mono text-[10.5px] text-faint">
                            {JSON.stringify(tokenizer.pre_tokenization)}
                          </span>
                        ) : null}
                      </SpecRow>
                      <SpecRow label="Decoder">
                        {componentLabel(tokenizer.decoder, DECODER_LABELS)}
                      </SpecRow>
                    </div>
                    <div>
                      <SpecRow label="Created">{formatDateTime(tokenizer.created_at)}</SpecRow>
                      <SpecRow label="Updated">{formatDateTime(tokenizer.updated_at)}</SpecRow>
                      <SpecRow label="Artifact SHA-256">
                        {tokenizer.artifact_sha256 ? (
                          <span className="break-all font-mono text-[10.5px] text-subtle">{tokenizer.artifact_sha256}</span>
                        ) : (
                          'Not available yet'
                        )}
                      </SpecRow>
                      <SpecRow label="Checksum verification">
                        {tokenizer.artifact_checksum_valid === true ? (
                          <Badge tone="success">Verified</Badge>
                        ) : tokenizer.artifact_checksum_valid === false ? (
                          <Badge tone="danger">Mismatch</Badge>
                        ) : (
                          <Badge tone="outline">Not available</Badge>
                        )}
                      </SpecRow>
                      <SpecRow label="Special tokens">
                        {tokenizer.special_tokens.length === 0 ? (
                          'None'
                        ) : (
                          <span className="flex flex-wrap justify-end gap-1">
                            {tokenizer.special_tokens.map((token) => (
                              <span key={token} className="rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-[10.5px] text-subtle">
                                {token}
                              </span>
                            ))}
                          </span>
                        )}
                      </SpecRow>
                      <SpecRow label="Source">{SOURCE_LABELS[tokenizer.source]}</SpecRow>
                    </div>
                  </dl>
                </div>
              </section>

              <TokenizerInspector tokenizerId={tokenizer.id} ready={ready && tokenizer.artifact_checksum_valid !== false} />
            </div>
          </div>

          <ProvenancePanel tokenizer={tokenizer} />

          <div className="grid grid-cols-12 gap-4">
            <section className="panel col-span-12 overflow-hidden lg:col-span-6" aria-labelledby="associated-models-heading">
              <PanelHeader
                title={`Associated models · ${tokenizer.associated_models.length}`}
                action={<Badge tone="outline">Model Studio</Badge>}
              />
              <h2 id="associated-models-heading" className="sr-only">Associated models</h2>
              {tokenizer.associated_models.length === 0 ? (
                <EmptyState
                  compact
                  icon={Braces}
                  title="No model versions linked"
                  description="Open a model version in Model Studio to link this tokenizer version after validating algorithm and vocabulary compatibility."
                />
              ) : (
                <ul className="divide-y divide-line">
                  {tokenizer.associated_models.map((item) => (
                    <li key={item.version_id}>
                      <Link
                        to={`/model-studio/${item.model_id}`}
                        className="flex items-center justify-between gap-3 px-5 py-3 transition-colors hover:bg-raised/40"
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-[12.5px] font-medium text-ink">{item.model_name}</span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">{item.model_identifier}</span>
                        </span>
                        <Badge tone="outline">{item.version}</Badge>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel col-span-12 overflow-hidden lg:col-span-6" aria-labelledby="associated-datasets-heading">
              <PanelHeader
                title={`Associated datasets · ${tokenizer.associated_datasets.length}`}
                action={<Badge tone="outline">Dataset Manager</Badge>}
              />
              <h2 id="associated-datasets-heading" className="sr-only">Associated datasets</h2>
              {tokenizer.associated_datasets.length === 0 ? (
                <EmptyState
                  compact
                  icon={Braces}
                  title="No dataset tokenization runs"
                  description="Open a dataset version in Dataset Manager and run token counting with this tokenizer to record real token counts."
                />
              ) : (
                <ul className="divide-y divide-line">
                  {tokenizer.associated_datasets.map((item) => (
                    <li key={item.tokenization_id}>
                      <Link
                        to={`/datasets/${item.dataset_id}`}
                        className="flex items-center justify-between gap-3 px-5 py-3 transition-colors hover:bg-raised/40"
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-[12.5px] font-medium text-ink">{item.dataset_name}</span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">
                            {item.version} · run {item.run_number} · {formatRelativeDate(item.created_at)}
                          </span>
                        </span>
                        <span className="flex shrink-0 flex-col items-end gap-1">
                          <Badge tone={TOKENIZATION_STATUS_TONES[item.status]}>{TOKENIZATION_STATUS_LABELS[item.status]}</Badge>
                          <span className="font-mono text-[10.5px] text-faint">
                            {item.token_count !== null ? `${formatNumber(item.token_count)} tokens` : 'Pending'}
                          </span>
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <ConfirmDialog
            open={deleteOpen}
            title="Delete this tokenizer version?"
            description="This permanently deletes the tokenizer version and removes its stored artifact when no other version uses it. It is blocked if any model version or dataset tokenization references it. This action cannot be undone."
            confirmLabel="Delete tokenizer"
            variant="danger"
            requireText={{
              value: tokenizer.identifier,
              label: `Type ${tokenizer.identifier} to confirm`,
            }}
            onConfirm={handleDelete}
            onClose={() => setDeleteOpen(false)}
          />
        </>
      ) : null}
    </div>
  );
}
