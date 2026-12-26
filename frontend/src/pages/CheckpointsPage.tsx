import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { History, Pin, PinOff, RotateCcw, ShieldCheck, Trash2 } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, trainingApi } from '@/lib/api';
import { formatBytes, formatDateTime, formatNumber } from '@/lib/format';
import type { Checkpoint, CheckpointStorageResponse } from '@/lib/types';

export function CheckpointsPage() {
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [total, setTotal] = useState(0);
  const [storage, setStorage] = useState<CheckpointStorageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<{ kind: string; id: string } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    Promise.all([
      trainingApi.listCheckpoints({ limit: 100, signal: controller.signal }),
      trainingApi.checkpointStorage(controller.signal),
    ])
      .then(([list, usage]) => {
        if (controller.signal.aborted) return;
        setCheckpoints(list.items);
        setTotal(list.total);
        setStorage(usage);
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(caught instanceof ApiError ? caught.message : 'Checkpoints could not be loaded.');
        setLoading(false);
      });
    return () => controller.abort();
  }, [reloadKey]);

  const run = async (kind: string, id: string, action: () => Promise<unknown>) => {
    setBusy({ kind, id });
    setError(null);
    try {
      await action();
      setReloadKey((key) => key + 1);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The action failed. Try again.');
    } finally {
      setBusy(null);
    }
  };

  const verify = (cp: Checkpoint) => run('verify', cp.id, () => trainingApi.verifyCheckpoint(cp.id));
  const pin = (cp: Checkpoint) =>
    run('pin', cp.id, () => trainingApi.pinCheckpoint(cp.id, !cp.pinned));
  const remove = (cp: Checkpoint) => {
    if (!window.confirm(`Delete checkpoint ${cp.id}? This cannot be undone.`)) return;
    void run('delete', cp.id, () => trainingApi.deleteCheckpoint(cp.id));
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operate"
        title="Checkpoints"
        description="All verified durable checkpoints for this account. Resume and load-weights actions stay in Training Center next to the source job configuration."
        actions={
          <Button variant="secondary" onClick={() => setReloadKey((key) => key + 1)}>
            Refresh
          </Button>
        }
      />

      {error ? (
        <ErrorState
          title="Checkpoint action failed"
          message={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : null}

      {storage ? (
        <section className="panel grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Checkpoint storage">
          <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
            <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Stored</p>
            <p className="mt-1 font-mono text-[16px] text-ink">{formatNumber(storage.checkpoint_count)}</p>
            <p className="mt-0.5 text-[11px] text-faint">
              {formatNumber(storage.resumable_count)} resumable · {formatNumber(storage.pinned_count)} pinned
            </p>
          </div>
          <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
            <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Storage</p>
            <p className="mt-1 font-mono text-[16px] text-ink">{formatBytes(storage.used_bytes)}</p>
            <p className="mt-0.5 text-[11px] text-faint">of {formatBytes(storage.limit_bytes)}</p>
          </div>
          <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
            <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Full / weights-only</p>
            <p className="mt-1 font-mono text-[16px] text-ink">
              {formatNumber(storage.by_type.full?.count ?? 0)} / {formatNumber(storage.by_type.weights_only?.count ?? 0)}
            </p>
            <p className="mt-0.5 text-[11px] text-faint">
              {formatBytes(storage.by_type.full?.bytes ?? 0)} · {formatBytes(storage.by_type.weights_only?.bytes ?? 0)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-canvas px-3 py-2.5">
            <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">Latest / failed</p>
            <p className="mt-1 font-mono text-[16px] text-ink">
              {formatNumber(storage.latest_count)} / {formatNumber(storage.failed_verification_count)}
            </p>
            <p className="mt-0.5 text-[11px] text-faint">{formatNumber(storage.active_resume_references)} active resume references</p>
          </div>
        </section>
      ) : null}

      <section className="panel overflow-hidden" aria-label="All checkpoints">
        {loading && checkpoints.length === 0 ? (
          <div className="space-y-2 p-5" role="status" aria-label="Loading checkpoints">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : checkpoints.length === 0 ? (
          <EmptyState
            icon={History}
            title="No checkpoints stored yet"
            description="Run a training job and wait for a checkpoint interval, a manual request, or completion. Verified checkpoints appear here."
            action={
              <Link
                to="/training"
                className="inline-flex h-9 items-center rounded-md bg-accent px-3.5 text-[13px] font-medium text-accent-ink hover:bg-accent-bright"
              >
                Open Training Center
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] text-left text-[12px]">
              <caption className="sr-only">All checkpoints owned by this account</caption>
              <thead className="border-b border-line bg-canvas/60 font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Checkpoint</th>
                  <th className="px-3 py-2.5 font-medium">Type</th>
                  <th className="px-3 py-2.5 font-medium">Step</th>
                  <th className="px-3 py-2.5 font-medium">Losses</th>
                  <th className="px-3 py-2.5 font-medium">Created</th>
                  <th className="px-3 py-2.5 font-medium">Size</th>
                  <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line align-top">
                {checkpoints.map((cp) => {
                  const rowBusy = busy?.id === cp.id;
                  return (
                    <tr key={cp.id}>
                      <td className="px-4 py-3">
                        <p className="break-all font-mono text-[10.5px] text-subtle">{cp.id}</p>
                        <p className="mt-0.5 font-mono text-[10px] text-faint">
                          {cp.strategy} · {cp.precision} · {cp.device} · {cp.trigger}
                        </p>
                        <p className="mt-1 flex flex-wrap gap-1.5">
                          {cp.is_latest ? <Badge tone="accent">latest</Badge> : null}
                          {cp.is_best ? <Badge tone="success">best</Badge> : null}
                          {cp.pinned ? <Badge tone="warning">pinned</Badge> : null}
                          {cp.in_use ? <Badge tone="warning">in use</Badge> : null}
                          <Badge tone={cp.verification_status === 'verified' ? 'success' : cp.verification_status === 'failed' ? 'danger' : 'neutral'}>
                            {cp.verification_status}
                          </Badge>
                        </p>
                      </td>
                      <td className="px-3 py-3">
                        <Badge tone={cp.checkpoint_type === 'full' ? 'accent' : 'outline'}>
                          {cp.checkpoint_type === 'full' ? 'full · resumable' : 'weights only'}
                        </Badge>
                        {!cp.resumable ? <p className="mt-1 text-[10.5px] text-faint">Cannot resume progress</p> : null}
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        step {formatNumber(cp.step)}
                        <span className="block text-faint">epoch {formatNumber(cp.epoch)}</span>
                      </td>
                      <td className="px-3 py-3 font-mono text-[11px] text-subtle">
                        val {cp.validation_loss === null ? '—' : cp.validation_loss.toFixed(4)}
                        <span className="block text-faint">
                          train {cp.train_loss === null ? '—' : cp.train_loss.toFixed(4)}
                        </span>
                      </td>
                      <td className="px-3 py-3 font-mono text-[10.5px] text-subtle">{formatDateTime(cp.created_at)}</td>
                      <td className="px-3 py-3 font-mono text-[10.5px] text-subtle">{formatBytes(cp.size_bytes)}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          <Button size="sm" variant="secondary" loading={rowBusy && busy?.kind === 'verify'} onClick={() => void verify(cp)}>
                            <ShieldCheck size={12} aria-hidden="true" />
                            Verify
                          </Button>
                          <Button size="sm" variant="secondary" loading={rowBusy && busy?.kind === 'pin'} onClick={() => void pin(cp)}>
                            {cp.pinned ? <PinOff size={12} aria-hidden="true" /> : <Pin size={12} aria-hidden="true" />}
                            {cp.pinned ? 'Unpin' : 'Pin'}
                          </Button>
                          <Link
                            to="/training"
                            className="inline-flex h-8 items-center gap-1 rounded-md border border-line px-2.5 text-[12px] text-subtle hover:border-line-strong hover:text-ink"
                          >
                            <RotateCcw size={12} aria-hidden="true" />
                            Resume in Training
                          </Link>
                          <Button
                            size="sm"
                            variant="dangerGhost"
                            loading={rowBusy && busy?.kind === 'delete'}
                            disabled={cp.pinned || cp.in_use}
                            onClick={() => remove(cp)}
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
            <p className="border-t border-line px-4 py-2.5 text-[11px] text-faint">
              Showing {checkpoints.length} of {formatNumber(total)} checkpoints. Pinned and in-use checkpoints cannot be deleted.
            </p>
          </div>
        )}
      </section>

      {error ? <Alert variant="error">{error}</Alert> : null}
    </div>
  );
}
