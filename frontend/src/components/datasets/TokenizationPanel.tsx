import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Braces } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { Field, Select } from '@/components/ui/Field';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, datasetsApi, tokenizersApi } from '@/lib/api';
import { formatNumber, formatRelativeDate } from '@/lib/format';
import {
  ALGORITHM_LABELS,
  TOKENIZATION_STATUS_LABELS,
  TOKENIZATION_STATUS_TONES,
  TOKENIZER_STATUS_LABELS,
} from '@/lib/tokenizers';
import type {
  DatasetDetail,
  DatasetTokenization,
  DatasetVersion,
  TokenizerSummary,
} from '@/lib/types';

function PanelHeader({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
      <h2 className="text-[13px] font-medium text-ink">{title}</h2>
      {action}
    </div>
  );
}

function latestCompletedForEachTokenizer(items: DatasetTokenization[]): DatasetTokenization[] {
  const latest = new Map<string, DatasetTokenization>();
  for (const item of items) {
    if (item.status !== 'completed') continue;
    const current = latest.get(item.tokenizer_id);
    if (!current || item.run_number > current.run_number) {
      latest.set(item.tokenizer_id, item);
    }
  }
  return Array.from(latest.values()).sort(
    (a, b) => (b.token_count ?? 0) - (a.token_count ?? 0),
  );
}

export function TokenizationPanel({
  dataset,
  version,
  archived,
}: {
  dataset: DatasetDetail;
  version: DatasetVersion;
  archived: boolean;
}) {
  const { push } = useToast();
  const [tokenizers, setTokenizers] = useState<TokenizerSummary[]>([]);
  const [tokenizersLoading, setTokenizersLoading] = useState(true);
  const [runs, setRuns] = useState<DatasetTokenization[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedTokenizerId, setSelectedTokenizerId] = useState('');
  const [includeDuplicates, setIncludeDuplicates] = useState(false);
  const [forceRerun, setForceRerun] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let active = true;
    setTokenizersLoading(true);
    tokenizersApi
      .list({ project_id: dataset.project_id, status: 'ready', limit: 100 })
      .then((response) => {
        if (active) setTokenizers(response.items);
      })
      .catch(() => {
        if (active) setTokenizers([]);
      })
      .finally(() => {
        if (active) setTokenizersLoading(false);
      });
    return () => {
      active = false;
    };
  }, [dataset.project_id]);

  useEffect(() => {
    const controller = new AbortController();
    setRunsLoading(true);
    setLoadError(null);
    datasetsApi
      .listTokenizations(dataset.id, version.id, { signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) {
          setRuns(response.items);
          setRunsLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setLoadError(caught instanceof ApiError ? caught.message : 'Tokenization runs could not be loaded.');
          setRunsLoading(false);
        }
      });
    return () => controller.abort();
  }, [dataset.id, version.id, reloadKey]);

  const activeRuns = runs.some((item) => item.status === 'queued' || item.status === 'running');
  useEffect(() => {
    if (!activeRuns) return;
    const timer = window.setInterval(() => setReloadKey((key) => key + 1), 1500);
    return () => window.clearInterval(timer);
  }, [activeRuns]);

  const selectedTokenizer = tokenizers.find((item) => item.id === selectedTokenizerId) ?? null;
  const existingForSelected = runs.some((item) => item.tokenizer_id === selectedTokenizerId);
  const needsForce = Boolean(selectedTokenizerId && existingForSelected);
  const blockedByDuplicate = needsForce && !forceRerun;
  const latestCompleted = latestCompletedForEachTokenizer(runs);
  const newestByTokenizer = new Map<string, number>();
  for (const item of runs) {
    newestByTokenizer.set(item.tokenizer_id, Math.max(newestByTokenizer.get(item.tokenizer_id) ?? 0, item.run_number));
  }

  const handleSubmit = async () => {
    if (!selectedTokenizerId || archived) return;
    setActionError(null);
    setPending(true);
    try {
      await datasetsApi.createTokenization(dataset.id, version.id, {
        tokenizer_id: selectedTokenizerId,
        force_rerun: forceRerun,
        include_duplicates: includeDuplicates,
      });
      push({
        kind: 'success',
        title: 'Tokenization queued',
        description: `${selectedTokenizer?.name ?? 'Tokenizer'} ${selectedTokenizer?.version ?? ''} · real token counting runs in the background.`,
      });
      setForceRerun(false);
      setSelectedTokenizerId('');
      setReloadKey((key) => key + 1);
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : 'Tokenization could not be queued.');
    } finally {
      setPending(false);
    }
  };

  return (
    <section className="panel overflow-hidden" aria-labelledby="tokenization-heading">
      <PanelHeader
        title="Tokenization"
        action={
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="outline">Real encoder counts</Badge>
            <Link
              to="/tokenizers"
              className="inline-flex h-7 items-center rounded-md border border-line bg-raised px-2.5 text-[11.5px] font-medium text-subtle transition-colors hover:border-line-strong hover:text-ink"
            >
              Manage tokenizers
            </Link>
          </div>
        }
      />
      <h2 id="tokenization-heading" className="sr-only">
        Dataset tokenization
      </h2>
      <div className="space-y-4 px-5 py-4">
        <p className="text-[12px] leading-5 text-muted">
          Token counts are produced by encoding every selected document with an actual tokenizer artifact. The immutable dataset version and its source file are not changed. Use the Dataset Pipeline below for batch encoding, splits, shuffling, and versioned training-ready sequence artifacts.
        </p>

        {archived ? (
          <Alert variant="info">
            This dataset is archived. Existing tokenization runs stay visible, and new runs are blocked until the dataset is restored.
          </Alert>
        ) : null}

        <div className="rounded-md border border-line bg-canvas p-4">
          {tokenizersLoading ? (
            <Skeleton className="h-9 w-full max-w-[420px]" />
          ) : tokenizers.length === 0 ? (
            <Alert variant="info">
              No ready tokenizer version exists in this project. Train or import a tokenizer in{' '}
              <Link to="/tokenizers" className="underline decoration-line-strong underline-offset-2 hover:text-ink">
                Tokenizers
              </Link>{' '}
              first.
            </Alert>
          ) : (
            <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
              <Field
                label="Tokenizer version"
                className="min-w-0 flex-1"
                error={actionError ?? undefined}
                hint={
                  selectedTokenizer
                    ? `${ALGORITHM_LABELS[selectedTokenizer.algorithm]} · ${formatNumber(selectedTokenizer.actual_vocab_size ?? selectedTokenizer.vocab_size)} actual tokens · ${TOKENIZER_STATUS_LABELS[selectedTokenizer.status]}`
                    : 'Only ready tokenizer versions from this project can process a dataset version.'
                }
              >
                <Select
                  value={selectedTokenizerId}
                  onChange={(event) => {
                    setSelectedTokenizerId(event.target.value);
                    setForceRerun(false);
                    setActionError(null);
                  }}
                  disabled={archived || pending}
                >
                  <option value="">Choose a tokenizer version</option>
                  {tokenizers.map((tokenizer) => (
                    <option key={tokenizer.id} value={tokenizer.id}>
                      {tokenizer.name} · {tokenizer.version} · {ALGORITHM_LABELS[tokenizer.algorithm]} ({formatNumber(tokenizer.actual_vocab_size ?? tokenizer.vocab_size)} tokens)
                    </option>
                  ))}
                </Select>
              </Field>
              <Button
                onClick={() => void handleSubmit()}
                loading={pending}
                disabled={!selectedTokenizerId || archived || blockedByDuplicate}
                className="lg:mb-[26px]"
              >
                <Braces size={14} aria-hidden="true" />
                Count tokens
              </Button>
            </div>
          )}

          {selectedTokenizer ? (
            <div className="mt-3 flex flex-col gap-2.5 border-t border-line pt-3">
              {needsForce ? (
                <Alert variant="warning">
                  This tokenizer version already has a tokenization run for this dataset version. Enable a new run to process it again explicitly.
                </Alert>
              ) : null}
              <div className="flex flex-wrap gap-x-5 gap-y-2">
                <label className="flex cursor-pointer items-center gap-2 text-[12px] text-subtle">
                  <input
                    type="checkbox"
                    checked={includeDuplicates}
                    onChange={(event) => setIncludeDuplicates(event.target.checked)}
                    disabled={pending}
                    className="h-4 w-4 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
                  />
                  Include duplicate records (default excludes them)
                </label>
                {needsForce ? (
                  <label className="flex cursor-pointer items-center gap-2 text-[12px] text-warning-bright">
                    <input
                      type="checkbox"
                      checked={forceRerun}
                      onChange={(event) => setForceRerun(event.target.checked)}
                      disabled={pending || archived}
                      className="h-4 w-4 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
                    />
                    Start a new processing run (force rerun)
                  </label>
                ) : null}
              </div>
              <p className="text-[11px] leading-4 text-faint">
                Special tokens are not added during counting. Reusing the same dataset version and tokenizer version is blocked unless a new run is explicitly requested.
              </p>
            </div>
          ) : null}
        </div>

        {latestCompleted.length >= 2 ? (
          <div>
            <p className="eyebrow">Comparison across tokenizers · latest completed run</p>
            <div className="mt-2 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {latestCompleted.map((item) => (
                <div key={item.id} className="rounded-md border border-line bg-canvas px-3.5 py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Link
                      to={`/tokenizers/${item.tokenizer_id}`}
                      className="truncate text-[12.5px] font-medium text-ink underline decoration-line-strong underline-offset-2 hover:text-accent-bright"
                    >
                      {item.tokenizer_name} · {item.tokenizer_version}
                    </Link>
                    <Badge tone="outline">{ALGORITHM_LABELS[item.tokenizer_algorithm]}</Badge>
                  </div>
                  <p className="mt-2 font-mono text-[20px] font-medium leading-none tracking-[-0.02em] text-ink">
                    {formatNumber(item.token_count ?? 0)}
                  </p>
                  <p className="mt-1.5 text-[11.5px] text-faint">
                    tokens · {formatNumber(item.document_count ?? 0)} documents · run {item.run_number}
                  </p>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[11px] leading-4 text-faint">
              All counts use the same dataset version {version.version}. Runs with different duplicate settings can cover different document sets.
            </p>
          </div>
        ) : null}

        <div>
          <p className="eyebrow">Tokenization runs</p>
          {loadError ? (
            <Alert variant="error" className="mt-2">
              {loadError}
            </Alert>
          ) : runsLoading && runs.length === 0 ? (
            <div className="mt-3 space-y-2" role="status" aria-label="Loading tokenization runs">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : runs.length === 0 ? (
            <EmptyState
              compact
              icon={Braces}
              title="No tokenization runs yet"
              description="Choose a ready tokenizer version above and count tokens to store real token counts for this dataset version."
            />
          ) : (
            <div className="mt-2 overflow-x-auto rounded-md border border-line bg-canvas">
              <table className="w-full min-w-[560px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-line bg-raised/40">
                    {['Tokenizer', 'Run', 'Status', 'Docs', 'Failed', 'Total tokens', 'Avg / doc'].map((label) => (
                      <th key={label} scope="col" className="px-2.5 py-2 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint first:pl-4">
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {runs.map((item) => (
                    <tr key={item.id} className="align-top">
                      <td className="px-2.5 py-3 pl-4">
                        <Link
                          to={`/tokenizers/${item.tokenizer_id}`}
                          className="text-[12.5px] font-medium text-ink underline decoration-line-strong underline-offset-2 hover:text-accent-bright"
                        >
                          {item.tokenizer_name}
                        </Link>
                        <p className="mt-0.5 font-mono text-[10.5px] text-faint">
                          {item.tokenizer_version} · {ALGORITHM_LABELS[item.tokenizer_algorithm]} · {formatRelativeDate(item.created_at)}
                        </p>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {newestByTokenizer.get(item.tokenizer_id) === item.run_number ? <Badge tone="outline">Latest</Badge> : null}
                          {item.processing_config.include_duplicates === true ? <Badge tone="warning">Includes duplicates</Badge> : null}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[11.5px] text-subtle">#{item.run_number}</td>
                      <td className="whitespace-nowrap px-2.5 py-3">
                        <Badge tone={TOKENIZATION_STATUS_TONES[item.status]} dot>
                          {TOKENIZATION_STATUS_LABELS[item.status]}
                        </Badge>
                        {item.error_message ? (
                          <p className="mt-1 max-w-[220px] whitespace-normal text-[11px] leading-4 text-danger-bright">{item.error_message}</p>
                        ) : null}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[11.5px] text-subtle">
                        {item.document_count !== null ? formatNumber(item.document_count) : '—'}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[11.5px] text-subtle">
                        {item.failed_document_count !== null ? formatNumber(item.failed_document_count) : '—'}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[12px] font-medium text-ink">
                        {item.token_count !== null ? formatNumber(item.token_count) : '—'}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[11.5px] text-subtle">
                        {typeof item.result_metadata?.average_tokens_per_document === 'number'
                          ? item.result_metadata.average_tokens_per_document.toFixed(2)
                          : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
