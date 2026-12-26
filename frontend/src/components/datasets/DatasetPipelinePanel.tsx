import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  Braces,
  ChevronLeft,
  ChevronRight,
  FileJson,
  Play,
  RotateCcw,
  SlidersHorizontal,
  X,
} from 'lucide-react';

import { PipelineConfigModal } from '@/components/datasets/PipelineConfigModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, datasetsApi, tokenizersApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { SPLIT_LABELS, SPLIT_TONES } from '@/lib/datasets';
import {
  formatBytes,
  formatDateTime,
  formatNumber,
  formatRelativeDate,
  pluralize,
} from '@/lib/format';
import {
  ACTIVE_PIPELINE_STATUSES,
  PIPELINE_STATUS_LABELS,
  PIPELINE_STATUS_TONES,
  configFromRun,
  configSummary,
} from '@/lib/pipeline';
import { ALGORITHM_LABELS } from '@/lib/tokenizers';
import type {
  DatasetDetail,
  DatasetPipelineArtifact,
  DatasetPipelineConfig,
  DatasetPipelineRun,
  DatasetVersion,
  PipelineSequenceListResponse,
  RecordSplit,
  TokenizerSummary,
} from '@/lib/types';

const SEQUENCE_PAGE_SIZE = 10;
const TOKEN_PREVIEW_LIMIT = 48;

function PanelHeader({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
      <h2 className="text-[13px] font-medium text-ink">{title}</h2>
      {action}
    </div>
  );
}

function MetaItem({ label, value, mono = true }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
        {label}
      </dt>
      <dd className={cn('mt-0.5 break-words text-[12px] text-subtle', mono && 'font-mono text-[11.5px]')}>
        {value}
      </dd>
    </div>
  );
}

function MetricBox({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">{label}</p>
      <p className="mt-1.5 font-mono text-[18px] font-medium leading-none tracking-[-0.02em] text-ink">
        {value}
      </p>
      {hint ? <p className="mt-1.5 text-[11px] leading-4 text-faint">{hint}</p> : null}
    </div>
  );
}

function ArtifactPanel({ artifact }: { artifact: DatasetPipelineArtifact }) {
  return (
    <div className="rounded-md border border-line bg-canvas p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
          <FileJson size={14} className="text-accent-bright" aria-hidden="true" />
          Training artifact
        </p>
        <Badge tone="success">Versioned</Badge>
      </div>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        <MetaItem label="Format" value={artifact.format} />
        <MetaItem label="Bytes" value={formatBytes(artifact.size_bytes)} />
        <MetaItem label="Created" value={formatDateTime(artifact.created_at)} />
        <MetaItem label="Media type" value={artifact.media_type} />
      </dl>
      <div className="mt-3">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
          Filename
        </p>
        <p className="mt-0.5 break-all font-mono text-[11.5px] text-subtle">{artifact.filename}</p>
      </div>
      <div className="mt-3">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
          SHA-256
        </p>
        <p className="mt-0.5 break-all font-mono text-[11px] text-muted">{artifact.sha256}</p>
      </div>
      <p className="mt-3 text-[11px] leading-4 text-faint">
        Existing artifacts are never overwritten. Identical bytes are content-addressed once and
        shared by hash.
      </p>
    </div>
  );
}

function RunDetail({
  run,
  dataset,
  version,
  archived,
  actionError,
  actionPending,
  onCancel,
  onResume,
}: {
  run: DatasetPipelineRun;
  dataset: DatasetDetail;
  version: DatasetVersion;
  archived: boolean;
  actionError: string | null;
  actionPending: string | null;
  onCancel: (run: DatasetPipelineRun) => void;
  onResume: (run: DatasetPipelineRun) => void;
}) {
  const config = configFromRun(run);
  const [sequenceSplit, setSequenceSplit] = useState<'all' | RecordSplit>('all');
  const [sequenceOffset, setSequenceOffset] = useState(0);
  const [sequenceData, setSequenceData] = useState<PipelineSequenceListResponse | null>(null);
  const [sequenceLoading, setSequenceLoading] = useState(false);
  const [sequenceError, setSequenceError] = useState<string | null>(null);
  const [sequenceReloadKey, setSequenceReloadKey] = useState(0);

  useEffect(() => {
    setSequenceSplit('all');
    setSequenceOffset(0);
    setSequenceData(null);
    setSequenceError(null);
  }, [run.id]);

  const artifact = run.artifact;
  const canInspect = run.status === 'completed' && artifact !== null;

  useEffect(() => {
    if (!canInspect) {
      setSequenceData(null);
      setSequenceLoading(false);
      setSequenceError(null);
      return;
    }
    const controller = new AbortController();
    setSequenceLoading(true);
    setSequenceError(null);
    datasetsApi
      .listPipelineSequences(dataset.id, version.id, run.id, {
        split: sequenceSplit === 'all' ? undefined : sequenceSplit,
        limit: SEQUENCE_PAGE_SIZE,
        offset: sequenceOffset,
        signal: controller.signal,
      })
      .then((response) => {
        if (!controller.signal.aborted) {
          setSequenceData(response);
          setSequenceLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setSequenceError(
            caught instanceof ApiError
              ? caught.message
              : 'Sequences could not be loaded from the artifact.',
          );
          setSequenceData(null);
          setSequenceLoading(false);
        }
      });
    return () => controller.abort();
  }, [
    canInspect,
    dataset.id,
    version.id,
    run.id,
    artifact?.sha256,
    sequenceSplit,
    sequenceOffset,
    sequenceReloadKey,
  ]);

  const outcomes = (run.result_metadata?.outcomes ?? {}) as Record<string, number>;
  const meta = run.result_metadata ?? {};
  const processingConfig = run.processing_config;
  const selectedDocuments = run.selected_documents;
  const start = sequenceData && sequenceData.total > 0 ? sequenceOffset + 1 : 0;
  const end = sequenceOffset + (sequenceData?.items.length ?? 0);

  return (
    <div className="space-y-4 border-t border-line px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[13px] font-medium text-ink">
              Run {run.run_number} · {run.tokenizer_name} {run.tokenizer_version}
            </h3>
            <Badge tone={PIPELINE_STATUS_TONES[run.status]} dot={run.status === 'running'}>
              {PIPELINE_STATUS_LABELS[run.status]}
            </Badge>
            {run.cancel_requested && run.status === 'cancelling' ? (
              <Badge tone="warning">Cancel requested</Badge>
            ) : null}
          </div>
          <p className="mt-1 text-[11.5px] text-faint">
            {configSummary(config)} · {ALGORITHM_LABELS[run.tokenizer_algorithm]} tokenizer · created{' '}
            {formatDateTime(run.created_at)}
          </p>
          <p className="mt-0.5 break-all font-mono text-[10.5px] text-faint">
            config {run.config_hash}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {run.can_resume ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onResume(run)}
              loading={actionPending === run.id}
              disabled={archived}
              title={archived ? 'Restore the dataset before resuming.' : undefined}
            >
              <RotateCcw size={13} aria-hidden="true" />
              Resume
            </Button>
          ) : null}
          {run.can_cancel && run.status !== 'cancelling' ? (
            <Button
              variant="dangerGhost"
              size="sm"
              onClick={() => onCancel(run)}
              loading={actionPending === run.id}
            >
              <X size={13} aria-hidden="true" />
              Cancel
            </Button>
          ) : null}
        </div>
      </div>

      {actionError ? <Alert variant="error">{actionError}</Alert> : null}
      {run.error_message ? (
        <Alert variant={run.status === 'failed' ? 'error' : 'warning'}>
          {run.error_message}
          {run.error_code ? (
            <span className="ml-1.5 font-mono text-[10.5px] opacity-80">({run.error_code})</span>
          ) : null}
        </Alert>
      ) : null}
      {run.status === 'cancelling' ? (
        <Alert variant="info">
          Cancellation was requested. The worker stops safely at the next batch boundary and keeps
          the saved cursor so the run can be resumed.
        </Alert>
      ) : null}
      {run.status === 'cancelled' && !run.error_message ? (
        <Alert variant="info">
          This run was cancelled at cursor {formatNumber(run.cursor)}. Resume continues from the
          saved cursor; processed documents are not repeated.
        </Alert>
      ) : null}
      {run.status === 'interrupted' && !run.error_message ? (
        <Alert variant="warning">
          The worker stopped before finishing. Resume continues from the saved cursor.
        </Alert>
      ) : null}
      {archived && run.can_resume ? (
        <Alert variant="info">Restore this dataset before resuming this pipeline run.</Alert>
      ) : null}

      <div className="rounded-md border border-line bg-canvas p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-[12px] font-medium text-ink">Batch progress</p>
          <p className="font-mono text-[11px] text-subtle">
            {run.progress_percent.toFixed(1)}% · {formatNumber(run.cursor)} of{' '}
            {formatNumber(selectedDocuments)} selected documents
          </p>
        </div>
        <div
          className="mt-2.5 h-2 overflow-hidden rounded-full bg-raised"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(run.progress_percent)}
          aria-label={`Pipeline run ${run.run_number} progress`}
        >
          <div
            className={cn(
              'h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none',
              run.status === 'failed' ? 'bg-danger' : run.status === 'completed' ? 'bg-success' : 'bg-accent',
            )}
            style={{ width: `${Math.max(0, Math.min(100, run.progress_percent))}%` }}
          />
        </div>
        <p className="mt-2 text-[11px] text-faint">
          {formatNumber(run.processed_batches)} batch
          {run.processed_batches === 1 ? '' : 'es'} persisted
          {run.total_batches !== null ? ` of ${formatNumber(run.total_batches)}` : ''} · batch size{' '}
          {run.batch_size} · cursor and staging offset are saved after every batch
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricBox
            label="Processed docs"
            value={formatNumber(run.processed_documents)}
            hint="Encoded and accepted into sequences"
          />
          <MetricBox
            label="Failed / skipped docs"
            value={formatNumber(run.failed_documents)}
            hint={`Empty ${formatNumber(outcomes.empty_documents ?? 0)} · invalid ${formatNumber(outcomes.invalid_documents ?? 0)} · tokenize ${formatNumber(outcomes.tokenization_failures ?? 0)} · overlong ${formatNumber(outcomes.overlong_skipped ?? 0)}`}
          />
          <MetricBox
            label="Remaining docs"
            value={formatNumber(run.remaining_documents)}
            hint={`${formatNumber(run.skipped_duplicate_documents)} duplicate${run.skipped_duplicate_documents === 1 ? '' : 's'} skipped`}
          />
          <MetricBox
            label="Sequences"
            value={run.sequence_count !== null ? formatNumber(run.sequence_count) : '—'}
            hint="Prepared output sequences"
          />
          <MetricBox
            label="Real tokens"
            value={run.total_tokens !== null ? formatNumber(run.total_tokens) : '—'}
            hint="Actual non-padding token IDs"
          />
          <MetricBox
            label="Padded tokens"
            value={run.total_padded_tokens !== null ? formatNumber(run.total_padded_tokens) : '—'}
            hint="Positions with attention mask 0"
          />
          <MetricBox
            label="Sequence length"
            value={formatNumber(run.sequence_length)}
            hint={config?.packing ? 'Packing enabled' : 'One document per sequence'}
          />
          <MetricBox
            label="Attempts / resumes"
            value={`${formatNumber(run.attempt_count)} / ${formatNumber(run.resumed_count)}`}
            hint={
              run.started_at
                ? `Started ${formatDateTime(run.started_at)}`
                : 'Waiting for a worker lease'
            }
          />
        </div>
      </div>

      {run.split_stats ? (
        <div>
          <p className="eyebrow">Statistics by split</p>
          <div className="mt-2 overflow-x-auto rounded-md border border-line bg-canvas">
            <table className="w-full min-w-[460px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  {['Split', 'Documents', 'Sequences', 'Real tokens', 'Padded', 'Truncated docs'].map(
                    (label) => (
                      <th
                        key={label}
                        scope="col"
                        className="px-3 py-2 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint first:pl-4 last:pr-4"
                      >
                        {label}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(['train', 'validation', 'test'] as const).map((split) => {
                  const stats = run.split_stats?.[split];
                  return (
                    <tr key={split}>
                      <td className="whitespace-nowrap py-2.5 pl-4 pr-3">
                        <Badge tone={SPLIT_TONES[split]}>{SPLIT_LABELS[split]}</Badge>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11.5px] text-subtle">
                        {formatNumber(stats?.documents ?? 0)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11.5px] text-subtle">
                        {formatNumber(stats?.sequences ?? 0)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11.5px] text-ink">
                        {formatNumber(stats?.tokens ?? 0)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11.5px] text-subtle">
                        {formatNumber(stats?.padded_tokens ?? 0)}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pl-3 pr-4 font-mono text-[11.5px] text-subtle">
                        {formatNumber(stats?.truncated_documents ?? 0)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-md border border-line bg-canvas p-3.5">
          <p className="text-[12px] font-medium text-ink">Processing configuration</p>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3">
            <MetaItem
              label="Split ratios"
              value={
                config
                  ? `${config.train_percent} / ${config.validation_percent} / ${config.test_percent}`
                  : '—'
              }
            />
            <MetaItem label="Split seed" value={config ? String(config.seed) : '—'} />
            <MetaItem
              label="Duplicate policy"
              value={config ? config.duplicate_policy : '—'}
            />
            <MetaItem
              label="Normalization"
              value={
                config
                  ? `${config.normalization}${config.lowercase ? ' + lowercase' : ''}${config.collapse_whitespace ? ' + whitespace' : ''}`
                  : '—'
              }
            />
            <MetaItem
              label="Shuffle"
              value={
                config
                  ? config.shuffle
                    ? `enabled · seed ${config.shuffle_seed}`
                    : 'disabled (source order)'
                  : '—'
              }
            />
            <MetaItem
              label="Truncation / padding"
              value={config ? `${config.truncation} / ${config.padding}` : '—'}
            />
            <MetaItem
              label="Packing"
              value={
                config
                  ? config.packing
                    ? `enabled · separator ${config.document_separator}`
                    : 'disabled'
                  : '—'
              }
            />
            <MetaItem
              label="Special tokens"
              value={
                config
                  ? `BOS ${config.add_bos ? (config.bos_token ?? 'missing') : 'off'} · EOS ${config.add_eos ? (config.eos_token ?? 'missing') : 'off'} · PAD ${config.padding === 'max_length' ? (config.pad_token ?? 'missing') : 'off'}`
                  : '—'
              }
            />
            <MetaItem label="Document policies" value={config ? `empty ${config.empty_policy} · invalid ${config.invalid_policy} · tokenizer ${config.error_policy}` : '—'} />
            <MetaItem
              label="Source version"
              value={String(processingConfig.dataset?.version ?? version.version)}
            />
            <MetaItem
              label="Source SHA-256"
              value={String(processingConfig.dataset?.source_sha256 ?? version.sha256)}
            />
            <MetaItem
              label="Tokenizer SHA-256"
              value={String(processingConfig.tokenizer?.artifact_sha256 ?? '—')}
            />
          </dl>
          <p className="mt-3 border-t border-line pt-2.5 font-mono text-[10px] uppercase tracking-[0.08em] text-faint">
            {String(meta.algorithm ?? 'streaming-batch-v1')} · {String(meta.split_algorithm ?? 'sha256-bucket-v1')} ·{' '}
            {String(meta.shuffle_algorithm ?? 'affine-permutation-v1')}
          </p>
        </div>

        {artifact ? (
          <ArtifactPanel artifact={artifact} />
        ) : (
          <div className="rounded-md border border-line bg-canvas p-3.5">
            <p className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
              <FileJson size={14} className="text-faint" aria-hidden="true" />
              Training artifact
            </p>
            <p className="mt-2 text-[12px] leading-5 text-muted">
              No artifact exists yet. Genesis writes the versioned JSONL artifact only after every
              document is processed and an open packed sequence is flushed.
            </p>
            <p className="mt-2 text-[11px] leading-4 text-faint">
              The future artifact stores the dataset and tokenizer versions, processing
              configuration, split information, checksums, document counts, sequence count, and
              actual token totals.
            </p>
          </div>
        )}
      </div>

      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="eyebrow">Sequence inspection</p>
            <p className="mt-1 text-[11.5px] text-faint">
              Read directly from the completed artifact after its SHA-256 checksum is verified.
            </p>
          </div>
          {sequenceData ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={sequenceData.checksum_valid ? 'success' : 'danger'}>
                {sequenceData.checksum_valid ? 'Checksum valid' : 'Checksum mismatch'}
              </Badge>
              <Badge tone="outline">{sequenceData.artifact_format}</Badge>
            </div>
          ) : null}
        </div>

        {!canInspect ? (
          <p className="mt-2 rounded-md border border-line bg-canvas px-3.5 py-3 text-[12px] leading-5 text-muted">
            Sequences appear here after this run completes. Cancelled and interrupted runs keep
            their saved cursor and staging files until resumed.
          </p>
        ) : (
          <>
            <div className="mt-2.5 flex flex-wrap items-center gap-2.5">
              <label className="sr-only" htmlFor={`sequence-split-${run.id}`}>
                Filter sequences by split
              </label>
              <select
                id={`sequence-split-${run.id}`}
                value={sequenceSplit}
                onChange={(event) => {
                  setSequenceSplit(event.target.value as 'all' | RecordSplit);
                  setSequenceOffset(0);
                }}
                className="control select-control h-8 w-auto text-[12px]"
              >
                <option value="all">All splits</option>
                <option value="train">Train only</option>
                <option value="validation">Validation only</option>
                <option value="test">Test only</option>
              </select>
              {sequenceData ? (
                <span className="font-mono text-[10.5px] text-faint">
                  {formatNumber(sequenceData.total)} matching{' '}
                  {pluralize(sequenceData.total, 'sequence')}
                </span>
              ) : null}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setSequenceReloadKey((key) => key + 1)}
                disabled={sequenceLoading}
              >
                Re-verify
              </Button>
            </div>

            {sequenceError ? (
              <Alert variant="error" className="mt-2.5">
                {sequenceError}
              </Alert>
            ) : sequenceLoading && !sequenceData ? (
              <div className="mt-3 space-y-2" role="status" aria-label="Loading sequences">
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-20 w-full" />
              </div>
            ) : !sequenceData ? (
              <div className="mt-3 space-y-2">
                <Skeleton className="h-20 w-full" />
              </div>
            ) : sequenceData.items.length === 0 ? (
              <EmptyState
                compact
                icon={FileJson}
                title="No sequences match"
                description="This artifact has no sequences for the selected split. Choose another split or inspect the run statistics."
              />
            ) : (
              <>
                <div className="mt-2.5 divide-y divide-line overflow-hidden rounded-md border border-line bg-canvas">
                  {sequenceData.items.map((sequence) => {
                    const visible = sequence.input_ids.slice(0, TOKEN_PREVIEW_LIMIT);
                    const hidden = sequence.input_ids.length - visible.length;
                    return (
                      <div key={sequence.sequence_index} className="px-3.5 py-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[11.5px] font-medium text-ink">
                            #{sequence.sequence_index}
                          </span>
                          <Badge tone={SPLIT_TONES[sequence.split]}>
                            {SPLIT_LABELS[sequence.split]}
                          </Badge>
                          {sequence.truncated ? <Badge tone="warning">Truncated</Badge> : null}
                          <span className="font-mono text-[10.5px] text-faint">
                            {formatNumber(sequence.token_count)} real tokens ·{' '}
                            {formatNumber(sequence.padded_tokens)} padding · attention mask{' '}
                            {formatNumber(
                              sequence.attention_mask.reduce((sum, value) => sum + value, 0),
                            )}
                            /{formatNumber(sequence.attention_mask.length)}
                          </span>
                        </div>
                        <p className="mt-1 break-all font-mono text-[10.5px] text-faint">
                          documents: {sequence.document_ids.join(', ')}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-1">
                          {visible.map((tokenId, index) => {
                            const masked = sequence.attention_mask[index] === 0;
                            return (
                              <span
                                key={`${sequence.sequence_index}-${index}`}
                                title={
                                  masked
                                    ? `Token ID ${tokenId} · attention mask 0 (padding)`
                                    : `Token ID ${tokenId} · attention mask 1`
                                }
                                className={cn(
                                  'rounded border px-1.5 py-0.5 font-mono text-[10.5px] leading-4',
                                  masked
                                    ? 'border-dashed border-line bg-transparent text-faint'
                                    : 'border-line bg-raised text-subtle',
                                )}
                              >
                                {tokenId}
                              </span>
                            );
                          })}
                          {hidden > 0 ? (
                            <span className="px-1.5 py-0.5 font-mono text-[10.5px] text-faint">
                              +{formatNumber(hidden)} more tokens
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1.5 text-[10.5px] text-faint">
                          Dashed tokens have attention mask 0 (padding). Real token IDs are stored,
                          not estimates.
                        </p>
                      </div>
                    );
                  })}
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                  <p className="font-mono text-[10.5px] text-faint">
                    {formatNumber(start)}–{formatNumber(end)} of {formatNumber(sequenceData.total)}{' '}
                    matching sequences
                  </p>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setSequenceOffset(Math.max(0, sequenceOffset - SEQUENCE_PAGE_SIZE))}
                      disabled={sequenceOffset === 0 || sequenceLoading}
                    >
                      <ChevronLeft size={14} aria-hidden="true" />
                      Previous
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setSequenceOffset(sequenceOffset + SEQUENCE_PAGE_SIZE)}
                      disabled={end >= sequenceData.total || sequenceLoading}
                    >
                      Next
                      <ChevronRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export function DatasetPipelinePanel({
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
  const [runs, setRuns] = useState<DatasetPipelineRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createFields, setCreateFields] = useState<Record<string, string>>({});
  const [creating, setCreating] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionPending, setActionPending] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<DatasetPipelineRun | null>(null);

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
      .listPipelineRuns(dataset.id, version.id, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setRuns(response.items);
        setSelectedRunId((previous) =>
          previous && response.items.some((item) => item.id === previous)
            ? previous
            : (response.items[0]?.id ?? null),
        );
        setRunsLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setLoadError(
            caught instanceof ApiError ? caught.message : 'Pipeline history could not be loaded.',
          );
          setRunsLoading(false);
        }
      });
    return () => controller.abort();
  }, [dataset.id, version.id, reloadKey]);

  const hasActiveRuns = runs.some((run) => ACTIVE_PIPELINE_STATUSES.includes(run.status));
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => setReloadKey((key) => key + 1), 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns]);

  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? runs[0] ?? null;

  const openConfig = () => {
    if (archived) return;
    setCreateError(null);
    setCreateFields({});
    setModalOpen(true);
  };

  const handleCreate = async (payload: {
    tokenizer_id: string;
    config: DatasetPipelineConfig;
  }) => {
    setCreating(true);
    setCreateError(null);
    setCreateFields({});
    try {
      const created = await datasetsApi.createPipelineRun(dataset.id, version.id, payload);
      setModalOpen(false);
      setSelectedRunId(created.id);
      setActionError(null);
      push({
        kind: 'success',
        title: 'Pipeline queued',
        description: `Run ${created.run_number} · ${formatNumber(created.sequence_length)} tokens · batch size ${created.batch_size}`,
      });
      setReloadKey((key) => key + 1);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Record<string, string> = {};
        let general: string | null = null;
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field === 'config') {
            general = message;
          } else if (field.startsWith('config.')) {
            mapped[field.slice('config.'.length)] = message;
          } else {
            mapped[field] = message;
          }
        }
        setCreateFields(mapped);
        setCreateError(general ?? (Object.keys(mapped).length === 0 ? caught.message : null));
      } else {
        setCreateError('The pipeline run could not be queued. Try again.');
      }
    } finally {
      setCreating(false);
    }
  };

  const handleResume = async (run: DatasetPipelineRun) => {
    setActionPending(run.id);
    setActionError(null);
    try {
      await datasetsApi.resumePipelineRun(dataset.id, version.id, run.id);
      push({
        kind: 'success',
        title: 'Run resumed',
        description: `Run ${run.run_number} continues from cursor ${formatNumber(run.cursor)}.`,
      });
      setReloadKey((key) => key + 1);
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : 'The pipeline run could not be resumed.',
      );
    } finally {
      setActionPending(null);
    }
  };

  const handleCancelConfirm = async () => {
    if (!cancelTarget) return;
    const target = cancelTarget;
    setActionPending(target.id);
    setActionError(null);
    try {
      await datasetsApi.cancelPipelineRun(dataset.id, version.id, target.id);
      push({
        kind: 'success',
        title: 'Cancellation recorded',
        description:
          target.status === 'running'
            ? `Run ${target.run_number} will stop at the next batch boundary.`
            : `Run ${target.run_number} was cancelled.`,
      });
      setCancelTarget(null);
      setReloadKey((key) => key + 1);
    } finally {
      setActionPending(null);
    }
  };

  return (
    <section className="panel overflow-hidden" aria-labelledby="dataset-pipeline-heading">
      <PanelHeader
        title="Dataset pipeline"
        action={
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="outline">M3 · Streaming artifacts</Badge>
            <Button
              size="sm"
              onClick={openConfig}
              disabled={archived || tokenizersLoading}
              title={archived ? 'Restore the dataset before starting a pipeline run.' : undefined}
            >
              <SlidersHorizontal size={13} aria-hidden="true" />
              Configure run
            </Button>
          </div>
        }
      />
      <h2 id="dataset-pipeline-heading" className="sr-only">
        Dataset pipeline
      </h2>
      <div className="space-y-4 px-5 py-4">
        <p className="text-[12px] leading-5 text-muted">
          Turn this immutable dataset version into a versioned, training-ready JSONL sequence
          artifact. Documents are normalized, split, deterministically shuffled, batch-tokenized
          with a real tokenizer version, and prepared with explicit truncation, padding, attention
          masks, packing, and special-token policies. Original dataset records and splits are never
          modified.
        </p>

        {archived ? (
          <Alert variant="info">
            This dataset is archived. Pipeline history and artifacts stay visible. Restore it to
            start or resume a pipeline run.
          </Alert>
        ) : null}

        {!tokenizersLoading && tokenizers.length === 0 ? (
          <Alert variant="info">
            No ready tokenizer version exists in this project. Train or import a tokenizer in{' '}
            <Link
              to="/tokenizers"
              className="underline decoration-line-strong underline-offset-2 hover:text-ink"
            >
              Tokenizers
            </Link>{' '}
            before starting a dataset pipeline run.
          </Alert>
        ) : null}

        <div>
          <p className="eyebrow">Processing history</p>
          {loadError ? (
            <ErrorState
              title="Pipeline history could not be loaded"
              message={loadError}
              onRetry={() => setReloadKey((key) => key + 1)}
              className="mt-2 border-0 bg-transparent"
            />
          ) : runsLoading && runs.length === 0 ? (
            <div className="mt-3 space-y-2" role="status" aria-label="Loading pipeline runs">
              <Skeleton className="h-11 w-full" />
              <Skeleton className="h-11 w-full" />
            </div>
          ) : runs.length === 0 ? (
            <EmptyState
              compact
              icon={Play}
              title="No pipeline runs yet"
              description="Configure a run to choose the tokenizer, split ratios, normalization, shuffling, batching, and sequence preparation policies."
              action={
                <Button size="sm" onClick={openConfig} disabled={archived}>
                  <SlidersHorizontal size={13} aria-hidden="true" />
                  Configure run
                </Button>
              }
            />
          ) : (
            <div className="mt-2 overflow-x-auto rounded-md border border-line bg-canvas">
              <table className="w-full min-w-[680px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-line bg-raised/40">
                    {['Run', 'Tokenizer', 'Status', 'Progress', 'Output', 'Actions'].map((label) => (
                      <th
                        key={label}
                        scope="col"
                        className="px-2.5 py-2 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint first:pl-4 last:pr-4"
                      >
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {runs.map((run) => {
                    const active = selectedRun?.id === run.id;
                    const busy = actionPending === run.id;
                    return (
                      <tr
                        key={run.id}
                        className={cn('align-top', active ? 'bg-accent-soft' : 'hover:bg-raised/30')}
                      >
                        <td className="px-2.5 py-3 pl-4">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedRunId(run.id);
                              setActionError(null);
                            }}
                            aria-pressed={active}
                            className="rounded font-mono text-[12px] font-medium text-ink underline decoration-line-strong underline-offset-2 transition-colors hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                          >
                            Run {run.run_number}
                          </button>
                          <p className="mt-0.5 whitespace-nowrap text-[10.5px] text-faint">
                            {formatRelativeDate(run.created_at)}
                          </p>
                        </td>
                        <td className="px-2.5 py-3">
                          <p className="whitespace-nowrap text-[12px] font-medium text-subtle">
                            {run.tokenizer_name}
                          </p>
                          <p className="mt-0.5 whitespace-nowrap font-mono text-[10.5px] text-faint">
                            {run.tokenizer_version} · {ALGORITHM_LABELS[run.tokenizer_algorithm]}
                          </p>
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-3">
                          <Badge tone={PIPELINE_STATUS_TONES[run.status]} dot={run.status === 'running'}>
                            {PIPELINE_STATUS_LABELS[run.status]}
                          </Badge>
                        </td>
                        <td className="px-2.5 py-3">
                          <div className="min-w-[130px]">
                            <div className="flex items-center justify-between gap-2 font-mono text-[10.5px] text-subtle">
                              <span>{run.progress_percent.toFixed(0)}%</span>
                              <span className="text-faint">
                                {formatNumber(run.cursor)}/{formatNumber(run.selected_documents)}
                              </span>
                            </div>
                            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-raised">
                              <div
                                className={cn(
                                  'h-full rounded-full',
                                  run.status === 'failed'
                                    ? 'bg-danger'
                                    : run.status === 'completed'
                                      ? 'bg-success'
                                      : 'bg-accent',
                                )}
                                style={{ width: `${Math.max(0, Math.min(100, run.progress_percent))}%` }}
                              />
                            </div>
                            <p className="mt-1 whitespace-nowrap font-mono text-[10px] text-faint">
                              {formatNumber(run.processed_documents)} processed ·{' '}
                              {formatNumber(run.failed_documents)} failed
                            </p>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-3 font-mono text-[11px] text-subtle">
                          {run.sequence_count !== null ? (
                            <>
                              <span className="block text-ink">
                                {formatNumber(run.sequence_count)} sequences
                              </span>
                              <span className="mt-0.5 block text-[10.5px] text-faint">
                                {formatNumber(run.total_tokens ?? 0)} real tokens
                              </span>
                            </>
                          ) : (
                            <span className="text-faint">—</span>
                          )}
                          {run.artifact ? (
                            <span className="mt-0.5 block text-[10px] text-faint">
                              {formatBytes(run.artifact.size_bytes)} JSONL
                            </span>
                          ) : null}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-3 pr-4">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {run.can_resume ? (
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => void handleResume(run)}
                                loading={busy}
                                disabled={archived}
                                title={archived ? 'Restore the dataset before resuming.' : undefined}
                              >
                                <RotateCcw size={12} aria-hidden="true" />
                                Resume
                              </Button>
                            ) : null}
                            {run.can_cancel && run.status !== 'cancelling' ? (
                              <Button
                                variant="dangerGhost"
                                size="sm"
                                onClick={() => setCancelTarget(run)}
                                loading={busy}
                              >
                                <X size={12} aria-hidden="true" />
                                Cancel
                              </Button>
                            ) : null}
                            {run.status === 'cancelling' ? (
                              <span className="text-[11px] text-warning-bright">Cancelling…</span>
                            ) : null}
                            {!run.can_resume && !run.can_cancel ? (
                              <button
                                type="button"
                                onClick={() => setSelectedRunId(run.id)}
                                className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-[11.5px] text-muted transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                              >
                                <Braces size={12} aria-hidden="true" />
                                Inspect
                              </button>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {selectedRun ? (
          <RunDetail
            key={selectedRun.id}
            run={selectedRun}
            dataset={dataset}
            version={version}
            archived={archived}
            actionError={actionError}
            actionPending={actionPending}
            onCancel={(run) => setCancelTarget(run)}
            onResume={(run) => void handleResume(run)}
          />
        ) : null}
      </div>

      <PipelineConfigModal
        open={modalOpen}
        tokenizers={tokenizers}
        archived={archived}
        serverError={createError}
        serverFields={createFields}
        pending={creating}
        onClose={() => {
          if (!creating) setModalOpen(false);
        }}
        onSubmit={(payload) => void handleCreate(payload)}
      />

      <ConfirmDialog
        open={cancelTarget !== null}
        title={
          cancelTarget
            ? `Cancel pipeline run ${cancelTarget.run_number}?`
            : 'Cancel pipeline run?'
        }
        description={
          cancelTarget?.status === 'running' || cancelTarget?.status === 'cancelling'
            ? 'The worker stops safely at the next batch boundary. Staging files and the saved cursor stay available so the run can be resumed later.'
            : 'This queued or interrupted run stops before further processing. The saved cursor and staging files stay available so the run can be resumed later.'
        }
        confirmLabel="Cancel run"
        variant="danger"
        onConfirm={handleCancelConfirm}
        onClose={() => {
          if (!actionPending) setCancelTarget(null);
        }}
      />
    </section>
  );
}
