import { useEffect, useState } from 'react';

import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, platformApi } from '@/lib/api';
import { formatBytes, formatNumber, pluralize } from '@/lib/format';
import type { ResourceSummary } from '@/lib/types';

function StorageBar({ used, limit }: { used: number; limit: number }) {
  const percent = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  const width = `${percent}%`;
  return (
    <div
      className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
      role="progressbar"
      aria-label="Artifact storage used"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(percent)}
    >
      <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width }} />
    </div>
  );
}

function CountBox({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3.5 py-2.5">
      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">{label}</p>
      <p className="mt-1 font-mono text-[18px] font-medium leading-none text-ink">{value}</p>
      <p className="mt-1.5 text-[11px] leading-4 text-faint">{hint}</p>
    </div>
  );
}

export function ResourcesPanel() {
  const [data, setData] = useState<ResourceSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    platformApi
      .resources(controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setData(response);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setError(caught instanceof ApiError ? caught.message : 'Resource usage could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [reloadKey]);

  return (
    <section className="panel grid md:grid-cols-[232px_minmax(0,1fr)]" aria-labelledby="resources-heading">
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="resources-heading" className="text-[13px] font-medium text-ink">
          Resources
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Artifact storage, workspace counts, and enforced data limits for this instance. GPU Watcher
          monitors authorized compute environments, but GPU and compute quotas are not enforced in
          this build.
        </p>
      </div>
      <div className="p-5">
        {error && !data ? (
          <ErrorState
            title="Resources could not be loaded"
            message={error}
            onRetry={() => setReloadKey((key) => key + 1)}
            className="border-0 bg-transparent px-0 py-0"
          />
        ) : loading && !data ? (
          <div className="space-y-4" role="status" aria-label="Loading resources">
            <Skeleton className="h-3.5 w-40" />
            <Skeleton className="h-1.5 w-full" />
            <div className="grid gap-3 sm:grid-cols-2">
              {[0, 1, 2, 3].map((item) => (
                <Skeleton key={item} className="h-16 w-full" />
              ))}
            </div>
          </div>
        ) : data ? (
          <div className="space-y-6">
            <div>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="text-[12.5px] font-medium text-subtle">Artifact storage</h3>
                <p className="font-mono text-[11.5px] text-muted">
                  {formatBytes(data.storage.used_bytes)}
                  <span className="text-faint"> of {formatBytes(data.storage.limit_bytes)}</span>
                </p>
              </div>
              <div className="mt-2.5">
                <StorageBar used={data.storage.used_bytes} limit={data.storage.limit_bytes} />
              </div>
              <p className="mt-2 flex flex-wrap gap-x-2 gap-y-1 text-[11.5px] leading-4 text-faint">
                <span>
                  {formatNumber(data.storage.artifacts)}{' '}
                  {pluralize(data.storage.artifacts, 'stored file')} in the content-addressed store.
                </span>
                {Object.keys(data.storage.kinds).length > 0 ? (
                  <span>
                    {Object.entries(data.storage.kinds)
                      .map(([kind, count]) => `${kind.replace(/_/g, ' ')}: ${formatNumber(count)}`)
                      .join(' · ')}
                    .
                  </span>
                ) : null}
                <span>Files are deduplicated by SHA-256 and removed when no version uses them.</span>
              </p>
            </div>

            <div>
              <h3 className="text-[12.5px] font-medium text-subtle">Workspace records</h3>
              <div className="mt-2.5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <CountBox
                  label="Models"
                  value={formatNumber(data.counts.models)}
                  hint={`${formatNumber(data.counts.model_versions)} ${pluralize(data.counts.model_versions, 'version')}`}
                />
                <CountBox
                  label="Datasets"
                  value={formatNumber(data.counts.datasets)}
                  hint={`${formatNumber(data.counts.dataset_versions)} ${pluralize(data.counts.dataset_versions, 'version')}`}
                />
                <CountBox
                  label="Dataset records"
                  value={formatNumber(data.counts.dataset_records)}
                  hint="Stored rows across all versions"
                />
                <CountBox
                  label="Jobs"
                  value={formatNumber(data.counts.jobs_total)}
                  hint={`${formatNumber(data.counts.jobs_active)} active training jobs`}
                />
              </div>
            </div>

            <div>
              <h3 className="text-[12.5px] font-medium text-subtle">Enforced limits</h3>
              <dl className="mt-2.5 max-w-[620px] divide-y divide-line">
                <div className="flex items-start justify-between gap-6 py-2.5 first:pt-0">
                  <dt className="text-[12px] text-faint">Maximum upload per file</dt>
                  <dd className="text-right font-mono text-[11.5px] text-subtle">
                    {formatBytes(data.limits.max_upload_bytes)}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-6 py-2.5">
                  <dt className="text-[12px] text-faint">Total artifact storage</dt>
                  <dd className="text-right font-mono text-[11.5px] text-subtle">
                    {formatBytes(data.limits.max_storage_bytes)}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-6 py-2.5">
                  <dt className="text-[12px] text-faint">Maximum records per dataset version</dt>
                  <dd className="text-right font-mono text-[11.5px] text-subtle">
                    {formatNumber(data.limits.max_dataset_records)}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-6 py-2.5 last:pb-0">
                  <dt className="text-[12px] text-faint">Maximum characters per record</dt>
                  <dd className="text-right font-mono text-[11.5px] text-subtle">
                    {formatNumber(data.limits.max_record_chars)}
                  </dd>
                </div>
              </dl>
              <p className="mt-2 text-[11.5px] leading-5 text-faint">
                Limits come from server configuration and can be changed by the instance owner. No
                uploads or records can exceed these values.
              </p>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
