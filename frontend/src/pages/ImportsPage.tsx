import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowRight,
  CheckCircle2,
  Database,
  Download,
  FileSearch,
  Layers,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Field, Input, Select } from '@/components/ui/Field';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, importsApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatBytes, formatDateTime, formatNumber } from '@/lib/format';
import type {
  ImportArchitecturePreview,
  ImportCheckpointPlan,
  ImportCheckpointsPreview,
  ImportDatasetGroupPreview,
  ImportDatasetPreview,
  ImportedResourceResponse,
  ImportHistoryPreview,
  ImportSerializationEntry,
  ImportTokenizerPreview,
  ImportWeightsPreview,
  Project,
  SourceImportInventoryItem,
  SourceImportPreview,
  SourceImportRecord,
  SourceImportReportItem,
  SourceStatusResponse,
} from '@/lib/types';

type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

const COMPONENTS: Array<{ key: keyof SelectionState; label: string; description: string }> = [
  { key: 'import_tokenizer', label: 'Tokenizer', description: 'Verify BPE encode/decode and register an immutable tokenizer version.' },
  { key: 'import_architecture', label: 'Architecture & model', description: 'Normalize config, compare ON-U-001 profile, register model version.' },
  { key: 'import_datasets', label: 'Datasets', description: 'Stream records, preserve splits, checksums and duplicates.' },
  { key: 'import_weights', label: 'Model weights', description: 'Validate safetensors tensors and register artifacts (never overwrite).' },
  { key: 'import_training_history', label: 'Training history', description: 'Register a historical run with source-reported metrics.' },
  { key: 'import_checkpoints', label: 'Checkpoints', description: 'Safely inspect/convert checkpoints into the M5 format.' },
];

const STAGES = [
  'Select source',
  'Scan files',
  'Inspect compatibility',
  'Preview import',
  'Confirm import',
  'Execute import',
  'Verify artifacts',
  'Register resources',
  'Final report',
];

interface SelectionState {
  import_architecture: boolean;
  import_tokenizer: boolean;
  import_datasets: boolean;
  import_weights: boolean;
  import_checkpoints: boolean;
  import_training_history: boolean;
}

const DEFAULT_SELECTION: SelectionState = {
  import_architecture: true,
  import_tokenizer: true,
  import_datasets: true,
  import_weights: true,
  import_checkpoints: true,
  import_training_history: true,
};

function errorText(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    return caught.code ? `${caught.message} (${caught.code})` : caught.message;
  }
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function statusTone(status: string | undefined): BadgeTone {
  const value = (status || '').toLowerCase();
  if (['completed', 'verified', 'compatible', 'ready', 'ok'].includes(value)) return 'success';
  if (['partial', 'scanned', 'importing', 'compatible with warnings', 'verified_with_discrepancies', 'inspection_only'].includes(value)) return 'warning';
  if (['failed', 'incompatible', 'rejected', 'unsafe', 'not_found'].includes(value)) return 'danger';
  if (['unverified', 'missing', 'unavailable'].includes(value)) return 'neutral';
  return 'neutral';
}

function compatibilityTone(value: string | undefined): BadgeTone {
  if (value === 'Compatible') return 'success';
  if (value === 'Compatible with warnings') return 'warning';
  if (value === 'Incompatible') return 'danger';
  return 'neutral';
}

function listText(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (value && typeof value === 'object') {
    const obj = value as Record<string, unknown>;
    if (typeof obj.reason === 'string') {
      return typeof obj.line === 'number' && obj.line > 0 ? `line ${obj.line}: ${obj.reason}` : obj.reason;
    }
    if (typeof obj.message === 'string') return obj.message;
    return JSON.stringify(value);
  }
  return '—';
}

function InfoRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 border-b border-line/70 py-2 last:border-b-0 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <dt className="shrink-0 font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">{label}</dt>
      <dd className="min-w-0 break-words text-[12.5px] leading-5 text-subtle sm:text-right">{children}</dd>
    </div>
  );
}

function Panel({ title, icon, children, action }: { title: string; icon?: ReactNode; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="panel p-4 sm:p-5">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[13px] font-semibold tracking-[-0.01em] text-ink">
          {icon}
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function IssueList({ issues, tone = 'warning' }: { issues: unknown[] | undefined; tone?: 'warning' | 'danger' }) {
  if (!issues || issues.length === 0) return null;
  const text = tone === 'danger' ? 'text-danger-bright' : 'text-warning-bright';
  return (
    <ul className={cn('mt-2 space-y-1 text-[12px] leading-5', text)}>
      {issues.map((issue, index) => (
        <li key={index} className="flex gap-1.5">
          <span aria-hidden="true">•</span>
          <span>{listText(issue)}</span>
        </li>
      ))}
    </ul>
  );
}

function ArchitectureSection({ architecture }: { architecture?: ImportArchitecturePreview }) {
  if (!architecture || !architecture.available) {
    return <Alert variant="warning">{architecture?.issues?.[0] ?? 'No source architecture configuration was found. Nothing is fabricated.'}</Alert>;
  }
  const config = architecture.normalized_config ?? {};
  const fields = architecture.field_sources ?? {};
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={statusTone(architecture.status)}>{architecture.status}</Badge>
        <Badge tone={compatibilityTone(architecture.compatibility)}>{architecture.compatibility}</Badge>
        {architecture.files?.map((file) => (
          <span key={file} className="font-mono text-[10.5px] text-faint">{file}</span>
        ))}
      </div>
      <dl className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
        <InfoRow label="Parameters (source config)">{architecture.parameter_count != null ? formatNumber(architecture.parameter_count) : 'Unavailable'}</InfoRow>
        <InfoRow label="Documented ON-U-001">33,890,816</InfoRow>
        {['num_layers', 'hidden_size', 'attention_heads', 'feed_forward_size', 'context_length', 'vocab_size', 'activation', 'positional_encoding', 'norm', 'tie_embeddings', 'bias', 'num_kv_heads'].map((key) => (
          <InfoRow key={key} label={key}>
            <span>{String(config[key] ?? '—')}</span>
            {fields[key] ? (
              <span className="ml-1.5 font-mono text-[9.5px] uppercase tracking-[0.06em] text-faint">[{fields[key]}]</span>
            ) : null}
          </InfoRow>
        ))}
      </dl>
      {architecture.discrepancies && architecture.discrepancies.length > 0 ? (
        <div className="rounded-md border border-line bg-canvas p-3">
          <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Discrepancies vs documented profile (source wins)</p>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-left text-[12px]">
              <thead>
                <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
                  <th className="py-1.5 pr-3 font-medium">Field</th>
                  <th className="py-1.5 pr-3 font-medium">Source</th>
                  <th className="py-1.5 pr-3 font-medium">Documented</th>
                  <th className="py-1.5 font-medium">Origin</th>
                </tr>
              </thead>
              <tbody>
                {architecture.discrepancies.map((item) => (
                  <tr key={item.field} className="border-b border-line/60 last:border-0">
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-subtle">{item.field}</td>
                    <td className="py-1.5 pr-3 text-ink">{listText(item.source_value)}</td>
                    <td className="py-1.5 pr-3 text-muted">{listText(item.documented_value)}</td>
                    <td className="py-1.5 font-mono text-[10px] text-faint">{item.source ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
      <IssueList issues={architecture.issues} tone="danger" />
      <IssueList issues={architecture.warnings} />
    </div>
  );
}

function TokenizerSection({ tokenizer }: { tokenizer?: ImportTokenizerPreview }) {
  if (!tokenizer || !tokenizer.available) {
    return <Alert variant="warning">{tokenizer?.issues?.[0] ?? 'No usable tokenizer was discovered. It is marked unavailable and not fabricated; other components can still import.'}</Alert>;
  }
  const raw = tokenizer.raw_sections ?? {};
  const ed = tokenizer.encode_decode;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={statusTone(tokenizer.status)}>{tokenizer.status}</Badge>
        <Badge tone={compatibilityTone(tokenizer.compatibility)}>{tokenizer.compatibility}</Badge>
        <span className="font-mono text-[10.5px] text-faint">{tokenizer.source_file}</span>
      </div>
      <dl className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
        <InfoRow label="Algorithm">{tokenizer.algorithm ?? '—'}</InfoRow>
        <InfoRow label="Actual vocabulary">{tokenizer.vocab_size != null ? formatNumber(tokenizer.vocab_size) : '—'}</InfoRow>
        <InfoRow label="Normalizer">{raw.normalizer == null ? 'null' : raw.normalizer ? 'present' : 'absent'}</InfoRow>
        <InfoRow label="Pre-tokenizer">{raw.pre_tokenizer == null ? 'null' : raw.pre_tokenizer ? 'present' : 'absent'}</InfoRow>
        <InfoRow label="Decoder">{raw.decoder == null ? 'null' : raw.decoder ? 'present' : 'absent'}</InfoRow>
        <InfoRow label="Encode/decode test">
          {ed?.verified ? (
            <span className="text-success-bright">Verified (real encode + decode)</span>
          ) : (
            <span className="text-danger-bright">Not verified</span>
          )}
        </InfoRow>
        {ed?.token_ids ? <InfoRow label="Sample token IDs">{ed.token_ids.slice(0, 12).join(', ')}{ed.token_ids.length > 12 ? ' …' : ''}</InfoRow> : null}
        {ed?.decoded ? <InfoRow label="Decoded sample">{ed.decoded}</InfoRow> : null}
      </dl>
      <IssueList issues={tokenizer.issues} tone="danger" />
      <IssueList issues={tokenizer.warnings} />
    </div>
  );
}

function DatasetsSection({ datasets }: { datasets?: ImportDatasetPreview }) {
  const groups = datasets?.groups ?? [];
  if (groups.length === 0) {
    return <Alert variant="warning">No dataset files were discovered in this source.</Alert>;
  }
  return (
    <div className="space-y-3">
      {groups.map((group: ImportDatasetGroupPreview) => (
        <div key={`${group.identifier}-${group.version ?? ''}`} className="rounded-md border border-line bg-canvas p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11.5px] text-ink">{group.identifier}{group.version ? ` · ${group.version}` : ''}</span>
            <Badge tone={compatibilityTone(group.compatibility)}>{group.compatibility ?? 'Unverified'}</Badge>
          </div>
          <dl className="mt-2 grid grid-cols-2 gap-x-5 sm:grid-cols-3">
            <InfoRow label="Format">{group.format ?? '—'}</InfoRow>
            <InfoRow label="Records">{formatNumber(group.record_count ?? 0)}</InfoRow>
            <InfoRow label="Tokens">{group.token_count != null ? formatNumber(group.token_count) : 'Unverified'}</InfoRow>
            <InfoRow label="Duplicates">{formatNumber(group.duplicate_count ?? 0)}</InfoRow>
            <InfoRow label="Malformed">{formatNumber(group.malformed_count ?? 0)}</InfoRow>
            <InfoRow label="Empty">{formatNumber(group.empty_count ?? 0)}</InfoRow>
          </dl>
          {group.token_count_method ? <p className="mt-1.5 text-[11px] text-faint">Token count method: {group.token_count_method}</p> : null}
          {group.splits && Object.keys(group.splits).length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {Object.entries(group.splits).map(([split, count]) => (
                <Badge key={split} tone="outline">{split}: {formatNumber(count)}</Badge>
              ))}
            </div>
          ) : null}
          {group.files && group.files.length > 0 ? (
            <ul className="mt-2 space-y-1 text-[11.5px] text-muted">
              {group.files.map((file, index) => (
                <li key={`${file.relative_path}-${index}`} className="flex flex-wrap justify-between gap-2 font-mono text-[10.5px]">
                  <span>{file.relative_path}</span>
                  <span className="text-faint">{file.split ?? 'auto'} · {formatNumber(file.record_count ?? 0)} records · {file.sha256?.slice(0, 12) ?? '—'}</span>
                </li>
              ))}
            </ul>
          ) : null}
          <IssueList issues={group.issues} tone="danger" />
          <IssueList issues={group.warnings} />
        </div>
      ))}
      <IssueList issues={datasets?.warnings} />
    </div>
  );
}

function WeightsSection({ weights }: { weights?: ImportWeightsPreview }) {
  const entries = weights?.weights ?? [];
  if (entries.length === 0) return <Alert variant="warning">No model weight artifacts were discovered. Nothing is fabricated.</Alert>;
  return (
    <div className="space-y-3">
      {entries.map((entry) => {
        const validation = entry.validation;
        return (
          <div key={entry.relative_path} className="rounded-md border border-line bg-canvas p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="break-all font-mono text-[11px] text-ink">{entry.relative_path}</span>
              <div className="flex gap-1.5">
                <Badge tone={compatibilityTone(entry.compatibility)}>{entry.compatibility ?? 'Unverified'}</Badge>
                <Badge tone={entry.loadable ? 'success' : 'danger'}>{entry.loadable ? 'Loadable' : 'Not loadable'}</Badge>
              </div>
            </div>
            <dl className="mt-2 grid grid-cols-2 gap-x-5">
              <InfoRow label="Tensors">{entry.tensor_count != null ? formatNumber(entry.tensor_count) : '—'}</InfoRow>
              <InfoRow label="Parameters">{entry.parameter_count != null ? formatNumber(entry.parameter_count) : '—'}</InfoRow>
              <InfoRow label="Size">{entry.size_bytes != null ? formatBytes(entry.size_bytes) : '—'}</InfoRow>
              <InfoRow label="SHA-256"><span className="font-mono text-[10.5px]">{entry.sha256 ?? '—'}</span></InfoRow>
            </dl>
            {validation?.missing_tensors?.length ? <p className="mt-2 text-[11.5px] text-danger-bright">Missing: {validation.missing_tensors.slice(0, 8).join(', ')}</p> : null}
            {validation?.unexpected_tensors?.length ? <p className="mt-1 text-[11.5px] text-warning-bright">Unexpected: {validation.unexpected_tensors.slice(0, 8).join(', ')}</p> : null}
            {validation?.shape_mismatches?.length ? <p className="mt-1 text-[11.5px] text-danger-bright">{validation.shape_mismatches.length} tensor shape mismatch(es).</p> : null}
            <IssueList issues={entry.issues} tone="danger" />
            <IssueList issues={validation?.issues} tone="danger" />
          </div>
        );
      })}
    </div>
  );
}

function planLabel(plan: ImportCheckpointPlan): BadgeTone {
  if (plan.status === 'full_resumable') return 'success';
  if (plan.status === 'weights_only' || plan.status === 'weights_only_fallback') return 'warning';
  if (plan.status === 'inspection_only') return 'neutral';
  return 'danger';
}

function CheckpointsSection({ checkpoints }: { checkpoints?: ImportCheckpointsPreview }) {
  const plans = checkpoints?.plans ?? [];
  const serialization = checkpoints?.serialization_files ?? [];
  if (plans.length === 0 && serialization.length === 0) {
    return <Alert variant="info">No checkpoint descriptors or PyTorch checkpoint files were discovered.</Alert>;
  }
  return (
    <div className="space-y-4">
      {plans.length > 0 ? (
        <div className="space-y-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Checkpoint plans</p>
          {plans.map((plan) => (
            <div key={plan.descriptor_path} className="rounded-md border border-line bg-canvas p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="break-all font-mono text-[11px] text-ink">{plan.descriptor_path}</span>
                <div className="flex flex-wrap gap-1.5">
                  <Badge tone={planLabel(plan)}>{plan.status.replace(/_/g, ' ')}</Badge>
                  <Badge tone={plan.resumable ? 'success' : 'outline'}>{plan.resumable ? 'Resumable' : 'Not resumable'}</Badge>
                </div>
              </div>
              <dl className="mt-2 grid grid-cols-2 gap-x-5 sm:grid-cols-4">
                <InfoRow label="Type">{plan.checkpoint_type ?? '—'}</InfoRow>
                <InfoRow label="Trigger">{plan.trigger ?? '—'}</InfoRow>
                <InfoRow label="Step">{plan.step != null ? formatNumber(plan.step) : '—'}</InfoRow>
                <InfoRow label="Epoch">{plan.epoch != null ? formatNumber(plan.epoch) : '—'}</InfoRow>
                <InfoRow label="Tokens">{plan.tokens_processed != null ? formatNumber(plan.tokens_processed) : '—'}</InfoRow>
                <InfoRow label="Weights"><span className="break-all font-mono text-[10.5px]">{plan.weights_relative_path ?? '—'}</span></InfoRow>
              </dl>
              {plan.missing_state_components?.length ? (
                <p className="mt-2 text-[11.5px] text-warning-bright">Missing state: {plan.missing_state_components.join(', ')}</p>
              ) : null}
              <IssueList issues={plan.issues} tone="danger" />
              <IssueList issues={plan.warnings} />
            </div>
          ))}
        </div>
      ) : null}
      {serialization.length > 0 ? (
        <div className="space-y-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">PyTorch / pickle safety inspection (no code execution)</p>
          {serialization.map((entry: ImportSerializationEntry) => (
            <div key={entry.relative_path} className="rounded-md border border-line bg-canvas p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="break-all font-mono text-[11px] text-ink">{entry.relative_path}</span>
                <div className="flex flex-wrap gap-1.5">
                  <Badge tone="outline">{entry.format}</Badge>
                  <Badge tone={entry.safe_structure ? 'warning' : 'danger'}>
                    {entry.safe_structure ? 'Structural inspection only' : 'Rejected — unsafe'}
                  </Badge>
                </div>
              </div>
              <p className="mt-2 text-[11.5px] text-faint">
                Tensor storage files: {entry.tensor_storage_count ?? 0}. Weights importable: {entry.can_import_weights ? 'yes' : 'no'}. Training state recoverable: {entry.training_state_recoverable ? 'yes' : 'no'}.
              </p>
              <IssueList issues={entry.issues} tone="danger" />
              <IssueList issues={entry.warnings} />
            </div>
          ))}
        </div>
      ) : null}
      <IssueList issues={checkpoints?.issues} tone="danger" />
      <IssueList issues={checkpoints?.warnings} />
    </div>
  );
}

function HistorySection({ history }: { history?: ImportHistoryPreview }) {
  if (!history || !history.available) {
    return <Alert variant="warning">No training history metadata was discovered. Missing metrics are never fabricated.</Alert>;
  }
  const summary = history.summary ?? {};
  const metrics = history.metrics ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={statusTone(history.status)}>{history.status}</Badge>
        <Badge tone={compatibilityTone(history.compatibility)}>{history.compatibility}</Badge>
        <span className="font-mono text-[10.5px] text-faint">{history.source_file}</span>
      </div>
      <dl className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
        {['steps', 'epoch', 'tokens_seen', 'train_loss', 'validation_loss', 'learning_rate', 'throughput', 'started_at', 'finished_at', 'best_checkpoint', 'latest_checkpoint'].map((key) => (
          <InfoRow key={key} label={key}>{listText(summary[key] ?? '—')}</InfoRow>
        ))}
      </dl>
      <p className="text-[11.5px] text-faint">All values in this section are source-reported metadata, not Genesis-recalculated metrics.</p>
      {metrics.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[12px]">
            <thead>
              <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
                <th className="py-1.5 pr-3 font-medium">Kind</th>
                <th className="py-1.5 pr-3 font-medium">Step</th>
                <th className="py-1.5 pr-3 font-medium">Epoch</th>
                <th className="py-1.5 pr-3 font-medium">Loss</th>
                <th className="py-1.5 pr-3 font-medium">LR</th>
                <th className="py-1.5 font-medium">Tokens/s</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map((metric, index) => (
                <tr key={index} className="border-b border-line/60 last:border-0">
                  <td className="py-1.5 pr-3 font-mono text-[10.5px] text-subtle">{listText(metric.kind ?? metric.name)}</td>
                  <td className="py-1.5 pr-3 text-muted">{listText(metric.step)}</td>
                  <td className="py-1.5 pr-3 text-muted">{listText(metric.epoch)}</td>
                  <td className="py-1.5 pr-3 text-ink">{listText(metric.loss ?? metric.train_loss ?? metric.validation_loss)}</td>
                  <td className="py-1.5 pr-3 text-muted">{listText(metric.learning_rate)}</td>
                  <td className="py-1.5 text-muted">{listText(metric.tokens_per_second ?? metric.throughput)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Alert variant="info">The source history contains metadata only and no per-step metrics. No metric rows are invented.</Alert>
      )}
      <IssueList issues={history.issues} tone="danger" />
      <IssueList issues={history.warnings} />
    </div>
  );
}

function ResourceTable({ resources }: { resources: ImportedResourceResponse[] }) {
  if (resources.length === 0) return <EmptyState icon={Database} title="No provenance resources" description="No resources were registered by this import yet." compact />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-[12px]">
        <thead>
          <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
            <th className="py-2 pr-3 font-medium">Resource</th>
            <th className="py-2 pr-3 font-medium">Source relative path</th>
            <th className="py-2 pr-3 font-medium">Source SHA-256</th>
            <th className="py-2 pr-3 font-medium">Importer</th>
            <th className="py-2 pr-3 font-medium">Verification</th>
            <th className="py-2 font-medium">Warnings</th>
          </tr>
        </thead>
        <tbody>
          {resources.map((resource) => (
            <tr key={resource.id} className="border-b border-line/60 align-top last:border-0">
              <td className="py-2 pr-3">
                <span className="font-mono text-[10.5px] text-ink">{resource.resource_type}</span>
                <p className="mt-0.5 max-w-[180px] break-all font-mono text-[9.5px] text-faint">{resource.resource_id}</p>
              </td>
              <td className="py-2 pr-3 break-all font-mono text-[10.5px] text-muted">{resource.source_relative_path}</td>
              <td className="py-2 pr-3 font-mono text-[9.5px] text-faint" title={resource.source_sha256 ?? undefined}>{resource.source_sha256 ? `${resource.source_sha256.slice(0, 16)}…` : '—'}</td>
              <td className="py-2 pr-3 font-mono text-[10px] text-muted">v{resource.importer_version}</td>
              <td className="py-2 pr-3"><Badge tone={statusTone(resource.verification_status)}>{resource.verification_status}</Badge></td>
              <td className="py-2 text-[11px] text-muted">{resource.warnings.length ? resource.warnings.join(' ') : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReportItems({ items }: { items: SourceImportReportItem[] }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1.5">
      {items.map((item, index) => (
        <div key={`${item.component}-${index}`} className="rounded-md border border-line bg-canvas p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] text-ink">{item.component}</span>
            <div className="flex flex-wrap gap-1.5">
              {item.code ? <Badge tone={statusTone(item.status)}>{item.code}</Badge> : null}
              <Badge tone={statusTone(item.status)}>{item.status.replace(/_/g, ' ')}</Badge>
            </div>
          </div>
          {item.message ? <p className="mt-1.5 text-[12px] leading-5 text-subtle">{item.message}</p> : null}
          {Array.isArray(item.issues) && item.issues.length > 0 ? <IssueList issues={item.issues} tone="danger" /> : null}
          {Array.isArray(item.warnings) && item.warnings.length > 0 ? <IssueList issues={item.warnings} /> : null}
        </div>
      ))}
    </div>
  );
}

function PreviewReport({ preview }: { preview: SourceImportPreview }) {
  const components = preview.components ?? {};
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {[
          ['architecture', 'Architecture'],
          ['tokenizer', 'Tokenizer'],
          ['datasets', 'Datasets'],
          ['weights', 'Weights'],
          ['checkpoints', 'Checkpoints'],
          ['training_history', 'Training history'],
        ].map(([key, label]) => {
          const component = components[key];
          return (
            <div key={key} className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-medium text-subtle">{label}</span>
                <Badge tone={component?.importable ? 'success' : statusTone(component?.status)}>
                  {component?.importable ? 'Importable' : (component?.status ?? 'unavailable').replace(/_/g, ' ')}
                </Badge>
              </div>
              <p className="mt-1.5 text-[11.5px] text-muted">{component?.compatibility ?? 'Unverified'}</p>
            </div>
          );
        })}
      </div>
      <Panel title="Architecture & ON-U-001 comparison"><ArchitectureSection architecture={preview.architecture} /></Panel>
      <Panel title="Tokenizer verification"><TokenizerSection tokenizer={preview.tokenizer} /></Panel>
      <Panel title="Dataset compatibility"><DatasetsSection datasets={preview.datasets} /></Panel>
      <Panel title="Weights & tensor validation"><WeightsSection weights={preview.weights} /></Panel>
      <Panel title="Checkpoint safety & conversion plans"><CheckpointsSection checkpoints={preview.checkpoints} /></Panel>
      <Panel title="Training history preview"><HistorySection history={preview.training_history} /></Panel>
    </div>
  );
}

function InventoryTable({ inventory }: { inventory: SourceImportInventoryItem[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-left text-[12px]">
        <thead>
          <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
            <th className="py-2 pr-3 font-medium">Relative path</th>
            <th className="py-2 pr-3 font-medium">Type</th>
            <th className="py-2 pr-3 font-medium">Size</th>
            <th className="py-2 pr-3 font-medium">SHA-256</th>
            <th className="py-2 pr-3 font-medium">Compatibility</th>
            <th className="py-2 font-medium">Verification</th>
          </tr>
        </thead>
        <tbody>
          {inventory.map((item) => (
            <tr key={item.relative_path} className="border-b border-line/60 align-top last:border-0">
              <td className="py-2 pr-3 break-all font-mono text-[11px] text-ink">{item.relative_path}</td>
              <td className="py-2 pr-3 font-mono text-[10px] text-muted">{item.file_type}</td>
              <td className="py-2 pr-3 whitespace-nowrap text-muted">{formatBytes(item.size_bytes)}</td>
              <td className="py-2 pr-3 font-mono text-[9.5px] text-faint" title={item.sha256 ?? undefined}>{item.sha256 ? `${item.sha256.slice(0, 16)}…` : '—'}</td>
              <td className="py-2 pr-3"><Badge tone={compatibilityTone(item.compatibility)}>{item.compatibility}</Badge></td>
              <td className="py-2"><Badge tone={statusTone(item.verification_status)}>{item.verification_status}</Badge></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function currentStage(record: SourceImportRecord): number {
  if (record.report?.verification) return 8;
  if (record.report?.status && record.status !== 'importing') return 8;
  if (record.status === 'scanned') return 2;
  if (record.status === 'importing') return 5;
  return 1;
}

export function ImportsPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialImport = searchParams.get('import');
  const initialProject = searchParams.get('project') ?? '';

  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [sourceStatus, setSourceStatus] = useState<SourceStatusResponse | null>(null);
  const [recentImports, setRecentImports] = useState<SourceImportRecord[]>([]);
  const [selected, setSelected] = useState<SourceImportRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(Boolean(initialImport));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [projectId, setProjectId] = useState(initialProject);
  const [sourcePath, setSourcePath] = useState('');
  const [projectIdentifier, setProjectIdentifier] = useState('');
  const [selection, setSelection] = useState<SelectionState>(DEFAULT_SELECTION);
  const [modelName, setModelName] = useState('');
  const [modelIdentifier, setModelIdentifier] = useState('');
  const [modelVersion, setModelVersion] = useState('');
  const [confirmed, setConfirmed] = useState(false);

  const [scanning, setScanning] = useState(false);
  const [importing, setImporting] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [resumingId, setResumingId] = useState<string | null>(null);

  const loadRecent = useCallback(async () => {
    try {
      const response = await importsApi.list({ limit: 30 });
      setRecentImports(response.items);
    } catch {
      // The main page state reports load errors; history is best-effort here.
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.allSettled([projectsApi.list({ limit: 100 }), importsApi.source()]).then(([projectsResult, sourceResult]) => {
      if (!active) return;
      if (projectsResult.status === 'fulfilled') {
        setProjects(projectsResult.value.items);
        setProjectId((current) => current || projectsResult.value.items[0]?.id || '');
      }
      if (sourceResult.status === 'fulfilled') setSourceStatus(sourceResult.value);
      setProjectsLoading(false);
    });
    void loadRecent();
    return () => {
      active = false;
    };
  }, [loadRecent]);

  useEffect(() => {
    if (!initialImport) return;
    let active = true;
    setDetailLoading(true);
    importsApi
      .get(initialImport)
      .then((record) => {
        if (!active) return;
        setSelected(record);
        setProjectId(record.project_id);
        setLoadError(null);
      })
      .catch((caught: unknown) => {
        if (active) setLoadError(errorText(caught, 'The import record could not be loaded.'));
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialImport]);

  const selectRecord = useCallback(
    (record: SourceImportRecord) => {
      setSelected(record);
      setProjectId(record.project_id);
      setConfirmed(false);
      setActionError(null);
      setSelection(DEFAULT_SELECTION);
      const next = new URLSearchParams(searchParams);
      next.set('import', record.id);
      next.set('project', record.project_id);
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const handleScan = async () => {
    if (!projectId) {
      setActionError('Create or select a project before scanning a source.');
      return;
    }
    setScanning(true);
    setActionError(null);
    try {
      const record = await importsApi.scan({
        project_id: projectId,
        source_path: sourcePath.trim() || null,
        provider: 'unexus',
        project_identifier: projectIdentifier.trim() || null,
      });
      setSelection(DEFAULT_SELECTION);
      setConfirmed(false);
      selectRecord(record);
      await loadRecent();
      push({ kind: 'success', title: 'Source scanned', description: `${record.inventory.length} file(s) inventoried read-only.` });
    } catch (caught) {
      setActionError(errorText(caught, 'The source directory could not be scanned.'));
    } finally {
      setScanning(false);
    }
  };

  const handleExecute = async () => {
    if (!selected || !confirmed) return;
    setImporting(true);
    setActionError(null);
    try {
      const record = await importsApi.execute(selected.id, {
        confirm: true,
        selection: {
          ...selection,
          model_name: modelName.trim() || null,
          model_identifier: modelIdentifier.trim() || null,
          model_version: modelVersion.trim() || null,
        },
      });
      setSelected(record);
      setConfirmed(false);
      await loadRecent();
      push({
        kind: record.status === 'completed' ? 'success' : record.status === 'partial' ? 'info' : 'error',
        title: `Import ${record.status}`,
        description: `${record.report.resources?.length ?? 0} provenance resource(s); ${record.report.failed_items?.length ?? 0} failed item(s).`,
      });
    } catch (caught) {
      setActionError(errorText(caught, 'The import could not be executed.'));
    } finally {
      setImporting(false);
    }
  };

  const handleVerify = async () => {
    if (!selected) return;
    setVerifying(true);
    setActionError(null);
    try {
      const record = await importsApi.verify(selected.id);
      setSelected(record);
      await loadRecent();
      const verification = record.report.verification;
      push({
        kind: verification?.ok ? 'success' : 'error',
        title: verification?.ok ? 'Artifacts verified' : 'Verification found problems',
        description: `${verification?.checked ?? 0} resources checked, ${verification?.failed ?? 0} failed.`,
      });
    } catch (caught) {
      setActionError(errorText(caught, 'Artifact verification failed to run.'));
    } finally {
      setVerifying(false);
    }
  };

  const handleResume = async (checkpointId: string) => {
    if (!selected) return;
    setResumingId(checkpointId);
    setActionError(null);
    try {
      const job = await importsApi.resume(selected.id, { checkpoint_id: checkpointId, mode: 'full' });
      push({
        kind: 'success',
        title: 'New Genesis job created from imported checkpoint',
        description: `Job ${job.id.slice(0, 8)} starts at step ${job.current_step}. It is a new Genesis job, distinct from the imported historical run.`,
      });
      navigate('/training');
    } catch (caught) {
      setActionError(errorText(caught, 'A Genesis training job could not be created from this checkpoint.'));
    } finally {
      setResumingId(null);
    }
  };

  const selectedProject = useMemo(() => projects.find((project) => project.id === projectId), [projects, projectId]);
  const preview = selected?.preview ?? {};
  const components = preview.components ?? {};
  const report = selected?.report ?? {};
  const stageIndex = selected ? currentStage(selected) : -1;
  const importableComponents = COMPONENTS.filter((component) => components[component.key]?.importable !== false);
  const resumeResources = (report.resources ?? []).filter(
    (resource) => resource.resource_type === 'checkpoint' && resource.details?.resumable === true,
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Develop"
        title="Import Manager"
        description="Read-only, confirmed and owner-scoped imports from an authorized uNexus source directory or ZIP archive into existing Genesis registries. Original files are never modified or fabricated."
        actions={
          <>
            {selectedProject ? (
              <Link
                to={`/unexus?project=${encodeURIComponent(selectedProject.id)}`}
                className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-raised px-3.5 text-[13px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
              >
                <Layers size={14} aria-hidden="true" />
                uNexus project view
              </Link>
            ) : null}
            <Button variant="secondary" onClick={() => void loadRecent()}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh history
            </Button>
          </>
        }
      />

      {actionError ? <Alert variant="error">{actionError}</Alert> : null}
      {loadError ? <ErrorState title="Import record unavailable" message={loadError} /> : null}

      <section className="panel p-4 sm:p-5" aria-label="Staged import workflow">
        <ol className="grid gap-2 sm:grid-cols-3 xl:grid-cols-9">
          {STAGES.map((label, index) => {
            const done = selected ? index < stageIndex : false;
            const active = selected ? index === stageIndex : index === 0;
            return (
              <li
                key={label}
                className={cn(
                  'flex items-center gap-2 rounded-md border px-2.5 py-2 text-[11px] leading-4',
                  done && 'border-success/25 bg-success-soft text-success-bright',
                  active && !done && 'border-accent/40 bg-accent-soft text-accent-bright',
                  !done && !active && 'border-line bg-canvas text-faint',
                )}
              >
                <span className="font-mono text-[9.5px]">{String(index + 1).padStart(2, '0')}</span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>

        <div className="mt-5 grid gap-4 lg:grid-cols-2">
          <div className="space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-faint">1 · Select source</p>
            <Field label="Project" hint="Imported resources are registered inside this project.">
              <Select value={projectId} onChange={(event) => setProjectId(event.target.value)} disabled={projectsLoading}>
                {projects.length === 0 ? <option value="">No projects available</option> : null}
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>{project.name} ({project.identifier})</option>
                ))}
              </Select>
            </Field>
            <Field
              label="Authorized source directory or ZIP archive"
              hint={
                sourceStatus?.source_configured && sourceStatus.source_available
                  ? 'An administrator-configured authorized source is available. Leave empty to use it, or enter another authorized source.'
                  : sourceStatus?.message ?? 'Leave empty to use an administrator-configured source when available.'
              }
            >
              <Input
                value={sourcePath}
                onChange={(event) => setSourcePath(event.target.value)}
                placeholder="/authorized/path/to/unexus-source"
                spellCheck={false}
                autoComplete="off"
              />
            </Field>
            <Field label="Original project identifier (optional)" hint="Defaults to the source configuration identifier, then the ON-U-001 documented identifier for label only.">
              <Input
                value={projectIdentifier}
                onChange={(event) => setProjectIdentifier(event.target.value)}
                placeholder="ON-U-001 or source-provided identifier"
              />
            </Field>
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => void handleScan()} loading={scanning} disabled={projectsLoading || projects.length === 0}>
                <FileSearch size={14} aria-hidden="true" />
                Scan source and build preview
              </Button>
              {sourceStatus ? (
                <span className="text-[11.5px] text-faint">
                  Configured source: {sourceStatus.source_configured ? (sourceStatus.source_available ? 'available' : 'unavailable') : 'not set'}
                </span>
              ) : null}
            </div>
            {projects.length === 0 && !projectsLoading ? (
              <Alert variant="warning">No projects exist. Create a project first from Projects, then start an import.</Alert>
            ) : null}
            <Alert variant="info">
              The source is opened read-only. Symlinks, path traversal, oversized/encrypted/ZIP-bomb archives and unsafe pickle files are rejected. Real ON-U-001 files are only imported when present; none are fabricated.
            </Alert>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-faint">Import history</p>
              <span className="text-[11px] text-faint">{recentImports.length} recent</span>
            </div>
            {recentImports.length === 0 ? (
              <EmptyState icon={Download} title="No imports yet" description="Scan an authorized source to create the first stored import preview." compact />
            ) : (
              <div className="max-h-[340px] space-y-1.5 overflow-y-auto pr-1">
                {recentImports.map((record) => (
                  <button
                    key={record.id}
                    type="button"
                    onClick={() => selectRecord(record)}
                    className={cn(
                      'w-full rounded-md border px-3 py-2.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                      selected?.id === record.id ? 'border-accent/50 bg-accent-soft' : 'border-line bg-canvas hover:border-line-strong hover:bg-raised',
                    )}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-ink">{record.source_label}</span>
                      <Badge tone={statusTone(record.status)}>{record.status}</Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-muted">
                      {record.original_project_identifier} · {record.inventory.length} files · {formatDateTime(record.created_at)}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>

      {detailLoading ? (
        <div className="space-y-3" role="status" aria-label="Loading import record">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : null}

      {selected ? (
        <div className="space-y-4">
          <section className="panel p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="eyebrow">Stored import · {selected.provider}</p>
                <h2 className="mt-1 break-all text-[18px] font-semibold tracking-[-0.02em] text-ink">{selected.source_label}</h2>
                <p className="mt-1 break-all text-[11px] text-faint">
                  Internal source reference: {selected.source_directory_id}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={statusTone(selected.status)}>{selected.status}</Badge>
                <Badge tone="outline">{selected.source_kind}</Badge>
                <Badge tone="outline">v{selected.importer_version}</Badge>
                {selected.status !== 'scanned' && selected.status !== 'importing' ? (
                  <Button variant="secondary" size="sm" onClick={() => void handleVerify()} loading={verifying}>
                    <ShieldCheck size={14} aria-hidden="true" />
                    Verify artifacts
                  </Button>
                ) : null}
              </div>
            </div>
            <dl className="mt-4 grid grid-cols-1 gap-x-6 md:grid-cols-2 xl:grid-cols-3">
              <InfoRow label="Import record"><span className="font-mono text-[10px]">{selected.id}</span></InfoRow>
              <InfoRow label="Project">
                <Link to={`/unexus?project=${encodeURIComponent(selected.project_id)}`} className="text-accent-bright hover:underline">
                  Open uNexus project view
                </Link>
              </InfoRow>
              <InfoRow label="Original project identifier">{selected.original_project_identifier}</InfoRow>
              <InfoRow label="Source directory id"><span className="font-mono text-[10px]">{selected.source_directory_id}</span></InfoRow>
              <InfoRow label="Scanned at">{formatDateTime(selected.created_at)}</InfoRow>
              <InfoRow label="Completed at">{selected.completed_at ? formatDateTime(selected.completed_at) : '—'}</InfoRow>
            </dl>
            {selected.warnings.length > 0 ? <IssueList issues={selected.warnings} /> : null}
            {selected.rejected_entries.length > 0 ? (
              <Alert variant="warning" className="mt-3">
                <p className="font-medium">{selected.rejected_entries.length} file(s) were rejected and not read/imported:</p>
                <ul className="mt-1 space-y-0.5 font-mono text-[10.5px]">
                  {selected.rejected_entries.slice(0, 12).map((entry) => (
                    <li key={`${entry.relative_path}-${entry.code}`}>{entry.relative_path}: {entry.code} — {entry.message}</li>
                  ))}
                </ul>
              </Alert>
            ) : null}
          </section>

          <Panel
            title={`File inventory (${selected.inventory.length})`}
            icon={<Database size={14} className="text-faint" aria-hidden="true" />}
            action={<Badge tone="outline">SHA-256 verified at scan</Badge>}
          >
            {selected.inventory.length === 0 ? (
              <EmptyState icon={Database} title="Empty inventory" description="No files were discovered in this source." compact />
            ) : (
              <InventoryTable inventory={selected.inventory} />
            )}
          </Panel>

          <div className="space-y-2">
            <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-faint">2–4 · Scan, compatibility and import preview</p>
            <PreviewReport preview={preview} />
          </div>

          {selected.status === 'scanned' ? (
            <Panel title="5–6 · Select components, confirm and execute" icon={<Upload size={14} className="text-faint" aria-hidden="true" />}>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {COMPONENTS.map((component) => {
                  const comp = components[component.key];
                  const unavailable = comp?.importable === false;
                  return (
                    <label
                      key={component.key}
                      className={cn(
                        'flex cursor-pointer items-start gap-2.5 rounded-md border p-3 transition-colors',
                        unavailable ? 'border-line bg-canvas opacity-70' : 'border-line bg-canvas hover:border-line-strong',
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={selection[component.key]}
                        onChange={(event) => setSelection((current) => ({ ...current, [component.key]: event.target.checked }))}
                        className="mt-0.5 h-4 w-4 accent-[#8492f7]"
                      />
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-medium text-ink">
                          {component.label}
                          {unavailable ? <Badge tone="warning">Unavailable</Badge> : null}
                        </span>
                        <span className="mt-1 block text-[11.5px] leading-4 text-muted">{component.description}</span>
                        <span className="mt-1 block font-mono text-[10px] text-faint">
                          {comp?.compatibility ?? 'Unverified'} · {comp?.status ?? 'unavailable'}
                        </span>
                      </span>
                    </label>
                  );
                })}
              </div>
              <p className="mt-2 text-[11.5px] text-faint">
                {importableComponents.length} of {COMPONENTS.length} components report an importable source artifact. Unavailable components are reported as failed items; independent components still import.
              </p>

              <div className="mt-4 grid gap-3 sm:grid-cols-3">
                <Field label="Model name (optional)">
                  <Input value={modelName} onChange={(event) => setModelName(event.target.value)} placeholder="Derived from source if empty" />
                </Field>
                <Field label="Model identifier (optional)">
                  <Input value={modelIdentifier} onChange={(event) => setModelIdentifier(event.target.value)} placeholder="Lowercase identifier" spellCheck={false} />
                </Field>
                <Field label="Model version (optional)">
                  <Input value={modelVersion} onChange={(event) => setModelVersion(event.target.value)} placeholder="v0.1" spellCheck={false} />
                </Field>
              </div>

              <label className="mt-4 flex cursor-pointer items-start gap-2.5 rounded-md border border-warning/30 bg-warning-soft p-3 text-[12px] leading-5 text-warning-bright">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(event) => setConfirmed(event.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-[#8492f7]"
                />
                <span>
                  I confirm this read-only import into the selected project. Existing models, tokenizers, datasets, artifacts and checkpoints are never overwritten. Imported historical runs are clearly marked as not executed by Genesis, and source files remain unchanged.
                </span>
              </label>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <Button onClick={() => void handleExecute()} loading={importing} disabled={!confirmed}>
                  <ArrowRight size={14} aria-hidden="true" />
                  Confirm and execute import
                </Button>
                {!confirmed ? <span className="text-[11.5px] text-faint">Explicit confirmation is required before execution.</span> : null}
              </div>
            </Panel>
          ) : null}

          {selected.status !== 'scanned' ? (
            <div className="space-y-4">
              <Panel
                title="6–9 · Execution report, verification and registered resources"
                icon={<CheckCircle2 size={14} className="text-faint" aria-hidden="true" />}
                action={<Badge tone={statusTone(selected.status)}>{selected.status}</Badge>}
              >
                {report.verification ? (
                  <Alert variant={report.verification.ok ? 'success' : 'error'} className="mb-4">
                    <p className="font-medium">
                      {report.verification.ok ? 'All imported artifacts verified.' : 'Artifact verification found problems.'}
                    </p>
                    <p className="mt-1">
                      {report.verification.checked} resources checked · {report.verification.failed} failed · source unchanged: {String(report.verification.source_unchanged)}.
                    </p>
                    {report.verification.items.filter((item) => item.status === 'failed').map((item) => (
                      <p key={`${item.resource_type}-${item.resource_id}`} className="mt-1 font-mono text-[10.5px]">
                        {item.resource_type} {item.resource_id.slice(0, 12)}…: {item.errors.join(' ')}
                      </p>
                    ))}
                  </Alert>
                ) : null}

                <div className="grid gap-4 lg:grid-cols-2">
                  <div>
                    <p className="mb-2 font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Stages</p>
                    <div className="space-y-1.5">
                      {(report.stages ?? []).map((stage) => (
                        <div key={stage.stage} className="flex items-start justify-between gap-3 rounded-md border border-line bg-canvas px-3 py-2">
                          <div>
                            <p className="font-mono text-[10.5px] text-ink">{stage.stage}</p>
                            <p className="mt-0.5 text-[11.5px] leading-4 text-muted">{stage.detail}</p>
                          </div>
                          <Badge tone={statusTone(stage.status)}>{stage.status}</Badge>
                        </div>
                      ))}
                    </div>
                  </div>
                  <div>
                    <p className="mb-2 font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
                      Failed items ({(report.failed_items ?? []).length})
                    </p>
                    {(report.failed_items ?? []).length === 0 ? (
                      <Alert variant="success">No failed items. Every selected component succeeded.</Alert>
                    ) : (
                      <div className="space-y-1.5">
                        <ReportItems items={report.failed_items ?? []} />
                      </div>
                    )}
                  </div>
                </div>

                <div className="mt-4">
                  <p className="mb-2 font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Component items</p>
                  <ReportItems items={report.items ?? []} />
                </div>
              </Panel>

              {resumeResources.length > 0 ? (
                <Panel title="Controlled resume from imported full checkpoint" icon={<ShieldCheck size={14} className="text-faint" aria-hidden="true" />}>
                  <p className="text-[12px] leading-5 text-muted">
                    Only verified, fully resumable M5 checkpoints are listed. Creating a job starts a new Genesis-executed run at the checkpoint step; it does not change the imported historical run.
                  </p>
                  <div className="mt-3 space-y-2">
                    {resumeResources.map((resource) => (
                      <div key={resource.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas px-3 py-2.5">
                        <div>
                          <p className="font-mono text-[11px] text-ink">Checkpoint {resource.resource_id.slice(0, 12)}…</p>
                          <p className="mt-0.5 text-[11.5px] text-muted">
                            {listText(resource.details.checkpoint_type)} · step {listText(resource.details.step)} · {resource.source_relative_path}
                          </p>
                        </div>
                        <Button size="sm" onClick={() => void handleResume(resource.resource_id)} loading={resumingId === resource.resource_id}>
                          <ArrowRight size={13} aria-hidden="true" />
                          Create new Genesis job
                        </Button>
                      </div>
                    ))}
                  </div>
                </Panel>
              ) : (
                <Alert variant="info">
                  No full resumable checkpoint is available in this import. Weights-only checkpoints remain non-resumable and cannot start a resumed job.
                </Alert>
              )}
            </div>
          ) : null}

          <Panel title={`Provenance & registered resources (${(report.resources ?? []).length})`} icon={<Layers size={14} className="text-faint" aria-hidden="true" />}>
            <p className="mb-3 text-[12px] leading-5 text-muted">
              Every imported resource keeps its original project identifier, source directory id, relative path, original SHA-256, import timestamp, importer version and verification status. Traceability is stored in Genesis, not in the read-only source.
            </p>
            {(report.resources ?? []).length > 0 ? (
              <ResourceTable resources={report.resources ?? []} />
            ) : (
              <Alert variant="info">No resources were registered for this import.</Alert>
            )}
          </Panel>
        </div>
      ) : null}

      {!selected && !detailLoading ? (
        <section className="panel">
          <EmptyState
            icon={ShieldAlert}
            title="Select a source to begin"
            description="Choose a project and an authorized uNexus source directory or ZIP archive, then scan it read-only to inspect the inventory, compatibility and safe import preview. Existing import records appear in history on the right."
          />
        </section>
      ) : null}
    </div>
  );
}
