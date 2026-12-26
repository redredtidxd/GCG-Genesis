import {
  AlertTriangle,
  History,
  Pin,
  PinOff,
  RotateCcw,
  ShieldCheck,
  Trash2,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Skeleton } from '@/components/ui/Skeleton';
import { formatBytes, formatDateTime, formatNumber } from '@/lib/format';
import { formatLoss } from '@/lib/training';
import type {
  Checkpoint,
  CheckpointDetail,
  CheckpointStorageResponse,
  CheckpointType,
  TrainingJob,
} from '@/lib/types';

const TYPE_LABELS: Record<CheckpointType, string> = {
  full: 'Full · resumable',
  weights_only: 'Weights only',
};

const TRIGGER_LABELS: Record<string, string> = {
  interval: 'Interval',
  manual: 'Manual',
  best: 'Best validation',
  final: 'Final',
};

function integrityBadge(cp: Checkpoint) {
  if (cp.verification_status === 'verified') {
    return <Badge tone="success">verified</Badge>;
  }
  if (cp.verification_status === 'failed') {
    return <Badge tone="danger">failed</Badge>;
  }
  return <Badge tone="neutral">pending</Badge>;
}

function manifestFiles(cp: CheckpointDetail): Array<[string, { sha256?: string; size_bytes?: number }]> {
  const files = cp.manifest?.files;
  if (typeof files !== 'object' || files === null) return [];
  return Object.entries(files as Record<string, { sha256?: string; size_bytes?: number }>);
}

export function CheckpointPanel({
  job,
  checkpoints,
  total,
  loading,
  error,
  storage,
  selected,
  detailLoading,
  busy,
  onInspect,
  onVerify,
  onTogglePin,
  onDelete,
  onResume,
  onRequestManual,
}: {
  job: TrainingJob;
  checkpoints: Checkpoint[];
  total: number;
  loading: boolean;
  error: string | null;
  storage: CheckpointStorageResponse | null;
  selected: CheckpointDetail | null;
  detailLoading: boolean;
  busy: { kind: string; id: string } | null;
  onInspect: (cp: Checkpoint) => void;
  onVerify: (cp: Checkpoint) => void;
  onTogglePin: (cp: Checkpoint) => void;
  onDelete: (cp: Checkpoint) => void;
  onResume: (cp: Checkpoint, mode: CheckpointType) => void;
  onRequestManual: (type: CheckpointType) => void;
}) {
  const requestBusy = busy?.kind === 'request';
  const usedPercent =
    storage && storage.limit_bytes > 0
      ? Math.min(100, (storage.used_bytes / storage.limit_bytes) * 100)
      : 0;

  return (
    <section className="panel overflow-hidden" aria-label="Checkpoint Manager">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3.5 sm:px-5">
        <div>
          <p className="eyebrow">M5 Checkpoint Manager</p>
          <h2 className="mt-1 flex items-center gap-2 text-[13px] font-medium text-ink">
            <History size={15} aria-hidden="true" />
            Durable checkpoints for this job
          </h2>
          <p className="mt-1 max-w-3xl text-[12px] leading-5 text-muted">
            Full checkpoints preserve model weights, optimizer, scheduler, gradient scaler, RNG
            states, dataset cursor, and progress at safe optimizer-step boundaries. Weights-only
            checkpoints restore model weights only and never resume optimizer or training progress.
            {total > 0 ? ` Showing ${checkpoints.length} of ${formatNumber(total)}.` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {job.checkpoint_requested ? (
            <Badge tone="accent">
              manual {job.checkpoint_request_type ?? 'full'} requested
            </Badge>
          ) : job.can_request_checkpoint ? (
            <>
              <Button
                size="sm"
                variant="secondary"
                loading={requestBusy}
                onClick={() => onRequestManual('full')}
              >
                Manual full
              </Button>
              <Button
                size="sm"
                variant="ghost"
                loading={requestBusy}
                onClick={() => onRequestManual('weights_only')}
              >
                Manual weights-only
              </Button>
            </>
          ) : (
            <span className="font-mono text-[10px] text-faint">
              Manual requests available while preparing, running, or validating
            </span>
          )}
        </div>
      </div>

      {storage ? (
        <div className="border-b border-line bg-canvas/40 px-4 py-3.5 sm:px-5">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                Stored checkpoints
              </p>
              <p className="mt-1 font-mono text-[15px] text-ink">
                {formatNumber(storage.checkpoint_count)}
              </p>
              <p className="mt-0.5 text-[11px] text-faint">
                {formatNumber(storage.resumable_count)} resumable ·{' '}
                {formatNumber(storage.pinned_count)} pinned
              </p>
            </div>
            <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                Checkpoint storage
              </p>
              <p className="mt-1 font-mono text-[15px] text-ink">
                {formatBytes(storage.used_bytes)}
              </p>
              <p className="mt-0.5 text-[11px] text-faint">
                of {formatBytes(storage.limit_bytes)} · {formatBytes(storage.remaining_bytes)}{' '}
                remaining
              </p>
            </div>
            <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                Full / weights-only
              </p>
              <p className="mt-1 font-mono text-[15px] text-ink">
                {formatNumber(storage.by_type.full?.count ?? 0)} /{' '}
                {formatNumber(storage.by_type.weights_only?.count ?? 0)}
              </p>
              <p className="mt-0.5 text-[11px] text-faint">
                {formatBytes(storage.by_type.full?.bytes ?? 0)} ·{' '}
                {formatBytes(storage.by_type.weights_only?.bytes ?? 0)}
              </p>
            </div>
            <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                Latest / failed
              </p>
              <p className="mt-1 font-mono text-[15px] text-ink">
                {formatNumber(storage.latest_count)} /{' '}
                {formatNumber(storage.failed_verification_count)}
              </p>
              <p className="mt-0.5 text-[11px] text-faint">Across all owner-scoped jobs</p>
            </div>
            <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                In-use resume references
              </p>
              <p className="mt-1 font-mono text-[15px] text-ink">
                {formatNumber(storage.active_resume_references)}
              </p>
              <p className="mt-0.5 text-[11px] text-faint">
                Protected while a resumed job is active
              </p>
            </div>
          </div>
          <div
            className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-raised"
            role="progressbar"
            aria-label="Checkpoint storage usage"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(usedPercent)}
          >
            <div
              className={
                storage.over_limit
                  ? 'h-full rounded-full bg-danger'
                  : 'h-full rounded-full bg-accent'
              }
              style={{ width: `${usedPercent}%` }}
            />
          </div>
          {storage.over_limit ? (
            <p className="mt-2 text-[11.5px] text-danger-bright">
              Checkpoint storage is over the configured limit. Retention still protects pinned,
              in-use, latest, best, manual, and the only valid resumable checkpoint.
            </p>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div className="px-4 pt-3 sm:px-5">
          <Alert variant="error">{error}</Alert>
        </div>
      ) : null}

      {loading && checkpoints.length === 0 ? (
        <div className="space-y-2 p-4 sm:p-5">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : checkpoints.length === 0 && !error ? (
        <div className="px-4 py-5 sm:px-5">
          <p className="rounded-md border border-dashed border-line px-3 py-4 text-[12px] leading-5 text-faint">
            No durable checkpoints have been saved for this job yet. Full checkpoints are written at
            the configured interval, when validation improves, on manual request, and at the end of
            training. Failed or in-progress writes never appear here as valid checkpoints.
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1220px] border-collapse text-left">
            <caption className="sr-only">Durable checkpoints for the selected training job</caption>
            <thead>
              <tr className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">Checkpoint</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Step</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Validation loss</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Created</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Size</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Integrity</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Resume compatibility</th>
                <th scope="col" className="px-4 py-2.5 text-right font-medium sm:px-5">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line align-top">
              {checkpoints.map((cp) => {
                const rowBusy = busy?.id === cp.id;
                const actionBusy = (kind: string) => rowBusy && busy?.kind === kind;
                return (
                  <tr key={cp.id} className="align-top">
                    <td className="px-4 py-3 sm:px-5">
                      <p className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={cp.checkpoint_type === 'full' ? 'accent' : 'outline'}>
                          {TYPE_LABELS[cp.checkpoint_type]}
                        </Badge>
                        <Badge tone="neutral">{TRIGGER_LABELS[cp.trigger] ?? cp.trigger}</Badge>
                        {cp.is_latest ? <Badge tone="accent">latest</Badge> : null}
                        {cp.is_best ? <Badge tone="success">best</Badge> : null}
                        {cp.pinned ? <Badge tone="warning">pinned</Badge> : null}
                        {cp.in_use ? <Badge tone="warning">in use</Badge> : null}
                      </p>
                      <p className="mt-1 font-mono text-[10px] leading-4 text-faint" title={cp.id}>
                        {cp.id}
                      </p>
                      <p className="mt-0.5 font-mono text-[10px] leading-4 text-faint">
                        {cp.strategy} · {cp.precision} · {cp.device} · {cp.format_version}
                      </p>
                    </td>
                    <td className="px-3 py-3 font-mono text-[11px] leading-4">
                      <p className="text-subtle">step {formatNumber(cp.step)}</p>
                      <p className="text-faint">epoch {formatNumber(cp.epoch)}</p>
                      <p className="text-faint">{formatNumber(cp.tokens_processed)} tokens</p>
                    </td>
                    <td className="px-3 py-3 font-mono text-[11px] leading-4">
                      <p className="text-subtle">{formatLoss(cp.validation_loss)}</p>
                      <p className="text-faint">train {formatLoss(cp.train_loss)}</p>
                      <p className="text-faint">best {formatLoss(cp.best_validation_loss)}</p>
                    </td>
                    <td className="px-3 py-3 font-mono text-[10.5px] leading-4 text-subtle">
                      {formatDateTime(cp.created_at)}
                      <p className="text-faint">verified {cp.last_verified_at ? formatDateTime(cp.last_verified_at) : '—'}</p>
                    </td>
                    <td className="px-3 py-3 font-mono text-[10.5px] leading-4 text-subtle">
                      {formatBytes(cp.size_bytes)}
                      <p className="text-faint">weights {formatBytes(cp.weights_size_bytes)}</p>
                      <p className="text-faint">
                        state {cp.state_size_bytes === null ? '—' : formatBytes(cp.state_size_bytes)}
                      </p>
                    </td>
                    <td className="px-3 py-3">
                      <p>{integrityBadge(cp)}</p>
                      {cp.verification_error ? (
                        <p className="mt-1 max-w-[210px] break-words text-[10.5px] leading-4 text-danger-bright">
                          {cp.verification_error}
                        </p>
                      ) : (
                        <p className="mt-1 font-mono text-[10px] text-faint">
                          sha {cp.artifact_sha256.slice(0, 12)}…
                        </p>
                      )}
                    </td>
                    <td className="px-3 py-3">
                      <p className="flex flex-wrap items-center gap-1.5">
                        {cp.can_resume ? (
                          <Badge tone="success">can resume</Badge>
                        ) : (
                          <Badge tone="outline">not resumable</Badge>
                        )}
                        {cp.can_load_weights ? <Badge tone="outline">weights load</Badge> : null}
                        {!cp.resumable ? <Badge tone="neutral">weights only</Badge> : null}
                      </p>
                      {cp.resume_blockers.length > 0 ? (
                        <ul className="mt-1.5 max-w-[240px] space-y-1 text-[10.5px] leading-4 text-muted">
                          {cp.resume_blockers.slice(0, 2).map((item) => (
                            <li key={item} className="flex items-start gap-1">
                              <AlertTriangle size={11} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
                              <span>{item}</span>
                            </li>
                          ))}
                          {cp.resume_blockers.length > 2 ? (
                            <li className="text-faint">+{cp.resume_blockers.length - 2} more reason(s) in details</li>
                          ) : null}
                        </ul>
                      ) : null}
                      {cp.compatibility_warnings.length > 0 && cp.resume_blockers.length === 0 ? (
                        <p className="mt-1.5 max-w-[240px] text-[10.5px] leading-4 text-faint">
                          {cp.compatibility_warnings[0]}
                        </p>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 text-right sm:px-5">
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        <Button size="sm" variant="ghost" onClick={() => onInspect(cp)}>
                          Details
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy('verify')}
                          onClick={() => onVerify(cp)}
                        >
                          <ShieldCheck size={12} aria-hidden="true" />
                          Verify
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy('pin')}
                          onClick={() => onTogglePin(cp)}
                        >
                          {cp.pinned ? (
                            <PinOff size={12} aria-hidden="true" />
                          ) : (
                            <Pin size={12} aria-hidden="true" />
                          )}
                          {cp.pinned ? 'Unpin' : 'Pin'}
                        </Button>
                        {cp.can_resume ? (
                          <Button
                            size="sm"
                            variant="primary"
                            loading={actionBusy('resume')}
                            onClick={() => onResume(cp, 'full')}
                          >
                            <RotateCcw size={12} aria-hidden="true" />
                            Resume
                          </Button>
                        ) : null}
                        {cp.can_load_weights ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={actionBusy('weights')}
                            onClick={() => onResume(cp, 'weights_only')}
                          >
                            Load weights
                          </Button>
                        ) : null}
                        <Button
                          size="sm"
                          variant="dangerGhost"
                          loading={actionBusy('delete')}
                          disabled={cp.pinned || cp.in_use}
                          title={
                            cp.pinned
                              ? 'Unpin this checkpoint before deleting it.'
                              : cp.in_use
                                ? 'This checkpoint is used by an active resumed job. Cancel that job before deleting it.'
                                : 'Delete with confirmation'
                          }
                          onClick={() => onDelete(cp)}
                        >
                          <Trash2 size={12} aria-hidden="true" />
                          Delete
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {selected ? (
        <div className="border-t border-line bg-canvas/40 px-4 py-4 sm:px-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="eyebrow">Checkpoint details</p>
              <h3 className="mt-1 break-all font-mono text-[12px] font-medium text-ink">
                {selected.id}
              </h3>
              <p className="mt-1 text-[11.5px] leading-4 text-muted">
                {TYPE_LABELS[selected.checkpoint_type]} · step {selected.step} · epoch{' '}
                {selected.epoch} · {TRIGGER_LABELS[selected.trigger] ?? selected.trigger} ·{' '}
                {formatDateTime(selected.created_at)}
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => onInspect(selected)}>
              {detailLoading ? 'Loading…' : 'Reload details'}
            </Button>
          </div>
          {detailLoading ? (
            <Skeleton className="mt-3 h-24 w-full" />
          ) : (
            <>
              <dl className="mt-3 grid gap-x-5 gap-y-2 text-[11px] leading-4 sm:grid-cols-2 xl:grid-cols-4">
                {[
                  ['Format', selected.format_version],
                  ['Contract', selected.contract_version],
                  ['Manifest SHA-256', selected.manifest_hash],
                  ['Artifact SHA-256', selected.artifact_sha256],
                  ['Weights SHA-256', selected.weights_sha256],
                  ['State SHA-256', selected.state_sha256 ?? 'Not stored (weights only)'],
                  ['Config hash', selected.config_hash],
                  ['Resumable', selected.resumable ? 'Yes — full state' : 'No — weights only'],
                ].map(([label, value]) => (
                  <div key={label} className="min-w-0 border-b border-line/70 pb-2">
                    <dt className="text-faint">{label}</dt>
                    <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">{value}</dd>
                  </div>
                ))}
              </dl>
              {selected.resume_blockers.length > 0 ? (
                <div className="mt-3">
                  <p className="text-[11.5px] font-medium text-warning-bright">Resume blockers</p>
                  <ul className="mt-1 space-y-1 text-[11.5px] leading-4 text-muted">
                    {selected.resume_blockers.map((item) => (
                      <li key={item} className="flex items-start gap-1.5">
                        <AlertTriangle size={12} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {selected.compatibility_warnings.length > 0 ? (
                <div className="mt-3">
                  <p className="text-[11.5px] font-medium text-subtle">Compatibility notes</p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-[11.5px] leading-4 text-muted">
                    {selected.compatibility_warnings.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {manifestFiles(selected).length > 0 ? (
                <div className="mt-3 overflow-x-auto rounded-md border border-line">
                  <table className="w-full border-collapse text-left text-[10.5px]">
                    <caption className="sr-only">Verified files inside this checkpoint archive</caption>
                    <thead>
                      <tr className="border-b border-line bg-canvas font-mono text-[9.5px] uppercase tracking-[0.08em] text-faint">
                        <th scope="col" className="px-3 py-2 font-medium">Archive member</th>
                        <th scope="col" className="px-3 py-2 font-medium">Size</th>
                        <th scope="col" className="px-3 py-2 font-medium">SHA-256</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line font-mono text-muted">
                      {manifestFiles(selected).map(([name, info]) => (
                        <tr key={name}>
                          <td className="px-3 py-1.5 text-subtle">{name}</td>
                          <td className="px-3 py-1.5">{formatBytes(info.size_bytes ?? 0)}</td>
                          <td className="px-3 py-1.5 break-all">{info.sha256 ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </section>
  );
}
