import { useEffect, useState } from 'react';
import { ScrollText } from 'lucide-react';

import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { ApiError, platformApi } from '@/lib/api';
import { formatDateTime, pluralize } from '@/lib/format';
import type { AuditEvent } from '@/lib/types';

const PAGE_SIZE = 25;

function humanize(value: string): string {
  return value.replace(/[._]/g, ' ');
}

export function AuditLogPanel() {
  const [items, setItems] = useState<AuditEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setLoadMoreError(null);
    platformApi
      .audit({ limit: PAGE_SIZE, offset: 0, signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) {
          setItems(response.items);
          setTotal(response.total);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setError(caught instanceof ApiError ? caught.message : 'The audit log could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [reloadKey]);

  const loadMore = async () => {
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const response = await platformApi.audit({ limit: PAGE_SIZE, offset: items.length });
      setItems((current) => {
        const known = new Set(current.map((item) => item.id));
        return [...current, ...response.items.filter((item) => !known.has(item.id))];
      });
      setTotal(response.total);
    } catch (caught) {
      setLoadMoreError(caught instanceof ApiError ? caught.message : 'More events could not be loaded. Try again.');
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <section className="panel grid md:grid-cols-[232px_minmax(0,1fr)]" aria-labelledby="audit-heading">
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="audit-heading" className="text-[13px] font-medium text-ink">
          Audit log
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Append-only history of who created, changed, imported, split, or deleted each resource.
          Events stay after a resource is deleted. Authentication events are not recorded yet.
        </p>
      </div>
      <div>
        {error ? (
          <ErrorState
            title="Audit log could not be loaded"
            message={error}
            onRetry={() => setReloadKey((key) => key + 1)}
            className="border-0 bg-transparent"
          />
        ) : loading ? (
          <div className="divide-y divide-line" role="status" aria-label="Loading audit log">
            {[0, 1, 2, 3, 4].map((item) => (
              <div key={item} className="space-y-2 px-5 py-3.5">
                <div className="h-3.5 w-2/3 animate-pulse rounded bg-raised motion-reduce:animate-none" />
                <div className="h-3 w-1/3 animate-pulse rounded bg-raised motion-reduce:animate-none" />
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={ScrollText}
            title="No audit events yet"
            description="Create a project, register a model version, or import a dataset to see events here."
            compact
          />
        ) : (
          <>
            <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-2.5">
              <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                Newest first
              </p>
              <p className="font-mono text-[10.5px] text-faint">
                {items.length} of {total} {pluralize(total, 'event')}
              </p>
            </div>
            <ol className="divide-y divide-line">
              {items.map((event) => (
                <li key={event.id} className="px-5 py-3">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                    <Badge tone="outline">{humanize(event.action)}</Badge>
                    <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-faint">
                      {humanize(event.resource_type)}
                    </span>
                  </div>
                  <p className="mt-1.5 break-words text-[12.5px] leading-5 text-subtle">{event.summary}</p>
                  <p className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[11px] leading-4 text-faint">
                    <span>{event.actor_name}</span>
                    <span aria-hidden="true">·</span>
                    <span title={event.created_at}>{formatDateTime(event.created_at)}</span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono" title={event.resource_id}>
                      {event.resource_id.slice(0, 8)}
                    </span>
                  </p>
                </li>
              ))}
            </ol>
            {loadMoreError ? (
              <p role="alert" className="border-t border-line px-5 py-2.5 text-[12px] text-danger-bright">
                {loadMoreError}
              </p>
            ) : null}
            {items.length < total ? (
              <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-3">
                <span className="text-[11.5px] text-faint">
                  {total - items.length} older {pluralize(total - items.length, 'event')} not shown yet.
                </span>
                <Button variant="secondary" size="sm" onClick={() => void loadMore()} loading={loadingMore}>
                  Load more
                </Button>
              </div>
            ) : null}
          </>
        )}
      </div>
    </section>
  );
}
