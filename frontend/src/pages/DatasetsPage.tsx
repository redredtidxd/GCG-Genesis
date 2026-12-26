import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ChevronRight, Database, FolderPlus, Plus, Search, SearchX } from 'lucide-react';

import { DatasetFormModal } from '@/components/datasets/DatasetFormModal';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, datasetsApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { FORMAT_LABELS } from '@/lib/datasets';
import { formatNumber, formatRelativeDate, pluralize, projectInitial } from '@/lib/format';
import type { DatasetListResponse, DatasetStatus, Project } from '@/lib/types';

type StatusFilter = 'all' | DatasetStatus;

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
];

function ListSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading datasets">
      {[0, 1, 2, 3].map((item) => (
        <div key={item} className="flex items-center gap-4 px-5 py-4">
          <Skeleton className="h-8 w-8 shrink-0" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-3.5 w-1/3" />
            <Skeleton className="h-3 w-1/5" />
          </div>
          <Skeleton className="hidden h-5 w-16 sm:block" />
          <Skeleton className="hidden h-3 w-24 lg:block" />
          <Skeleton className="hidden h-3 w-20 md:block" />
        </div>
      ))}
    </div>
  );
}

export function DatasetsPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProject = searchParams.get('project') ?? 'all';

  const [data, setData] = useState<DatasetListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoaded, setProjectsLoaded] = useState(false);

  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [projectFilter, setProjectFilter] = useState(initialProject);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(searchInput.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    projectsApi
      .list({ limit: 100 })
      .then((response) => {
        if (active) {
          setProjects(response.items);
          setProjectsLoaded(true);
        }
      })
      .catch(() => {
        if (active) setProjectsLoaded(true);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setData(null);

    datasetsApi
      .list({
        project_id: projectFilter === 'all' ? undefined : projectFilter,
        search: query || undefined,
        status: statusFilter === 'all' ? undefined : statusFilter,
        limit: 100,
        signal: controller.signal,
      })
      .then((response) => {
        if (!controller.signal.aborted) {
          setData(response);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setError(caught instanceof ApiError ? caught.message : 'Datasets could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [projectFilter, query, statusFilter, reloadKey]);

  const hasProjects = projects.length > 0;
  const hasFilters = query !== '' || projectFilter !== 'all' || statusFilter !== 'all';
  const defaultProjectId = projectFilter !== 'all' ? projectFilter : undefined;

  const setProject = (value: string) => {
    setProjectFilter(value);
    const next = new URLSearchParams(searchParams);
    if (value === 'all') next.delete('project');
    else next.set('project', value);
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => {
    setSearchInput('');
    setQuery('');
    setStatusFilter('all');
    setProject('all');
  };

  const openCreate = () => {
    if (!hasProjects) {
      push({ kind: 'info', title: 'Create a project first', description: 'Datasets belong to a project.' });
      return;
    }
    setCreateOpen(true);
  };

  const totalLabel = loading ? 'Loading' : `${data?.total ?? 0} ${pluralize(data?.total ?? 0, 'dataset')}`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Develop"
        title="Dataset Manager"
        description="Import text corpora, inspect real parsing diagnostics, and create reproducible train, validation, and test splits. Source files stay unchanged in the artifact store."
        actions={
          <Button onClick={openCreate} disabled={!projectsLoaded || !hasProjects}>
            <Plus size={15} aria-hidden="true" />
            New dataset
          </Button>
        }
      />

      <ContextHelp
        lessonIds={['importing-datasets', 'understanding-dataset-samples', 'duplicates-and-malformed-records']}
      />

      <section aria-label="Dataset list" className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line p-4 md:flex-row md:items-center md:justify-between">
          <div className="relative w-full md:max-w-[330px]">
            <Search
              size={15}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search datasets…"
              aria-label="Search datasets by name, identifier, or description"
              className="control h-9 pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={projectFilter}
              onChange={(event) => setProject(event.target.value)}
              aria-label="Filter by project"
              className="control select-control h-8 w-auto max-w-[210px] text-[12px]"
            >
              <option value="all">All projects</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
            <div
              role="group"
              aria-label="Filter by status"
              className="flex items-center gap-0.5 rounded-md border border-line bg-canvas p-0.5"
            >
              {STATUS_FILTERS.map((filter) => (
                <button
                  key={filter.value}
                  type="button"
                  aria-pressed={statusFilter === filter.value}
                  onClick={() => setStatusFilter(filter.value)}
                  className={cn(
                    'h-7 rounded px-2.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    statusFilter === filter.value ? 'bg-raised text-ink' : 'text-muted hover:text-ink',
                  )}
                >
                  {filter.label}
                </button>
              ))}
            </div>
            <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">{totalLabel}</span>
          </div>
        </div>

        {error ? (
          <ErrorState
            title="Datasets could not be loaded"
            message={error}
            onRetry={() => setReloadKey((key) => key + 1)}
            className="border-0 bg-transparent"
          />
        ) : loading || !data ? (
          <ListSkeleton />
        ) : data.items.length === 0 ? (
          hasFilters ? (
            <EmptyState
              icon={SearchX}
              title="No datasets match these filters"
              description="Try a different search term, project, or status filter."
              action={
                <Button variant="secondary" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              }
            />
          ) : projectsLoaded && !hasProjects ? (
            <EmptyState
              icon={FolderPlus}
              title="Create a project first"
              description="Datasets belong to a project. Create a project, then return here to import your first corpus."
              action={
                <Button size="sm" onClick={() => navigate('/projects')}>
                  Go to projects
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={Database}
              title="No datasets yet"
              description="Create a dataset collection, then import TXT, JSONL, CSV, or JSON files as immutable versions with real statistics."
              action={
                <Button size="sm" onClick={openCreate}>
                  <Plus size={14} aria-hidden="true" />
                  New dataset
                </Button>
              }
            />
          )
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  <th scope="col" className="py-2.5 pl-5 pr-3 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Dataset
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Project
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Latest version
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Records
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Status
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Updated
                  </th>
                  <th scope="col" className="w-12 py-2.5 pl-3 pr-5">
                    <span className="sr-only">Open dataset</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((dataset) => (
                  <tr key={dataset.id} className="group transition-colors hover:bg-raised/40">
                    <td className="py-3 pl-5 pr-3">
                      <Link
                        to={`/datasets/${dataset.id}`}
                        className="flex min-w-0 items-center gap-3 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-raised font-mono text-[11px] font-medium text-subtle">
                          {projectInitial(dataset.name)}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-[13px] font-medium text-ink transition-colors group-hover:text-accent-bright">
                            {dataset.name}
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">
                            {dataset.identifier}
                          </span>
                        </span>
                      </Link>
                    </td>
                    <td className="px-3 py-3 text-[12.5px] text-muted">
                      <Link to={`/projects/${dataset.project_id}`} className="rounded transition-colors hover:text-ink">
                        {dataset.project_name}
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      {dataset.latest_version ? (
                        <span className="flex items-center gap-2">
                          <Badge tone="outline">{FORMAT_LABELS[dataset.latest_version.format]}</Badge>
                          <span className="font-mono text-[11.5px] text-subtle">{dataset.latest_version.version}</span>
                          {dataset.latest_version.has_split ? <Badge tone="success">Split</Badge> : null}
                        </span>
                      ) : (
                        <span className="text-[12px] text-faint">No versions</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      {dataset.latest_version ? (
                        <>
                          <span className="block font-mono text-[11.5px] text-subtle">
                            {formatNumber(dataset.latest_version.record_count)}
                          </span>
                          {dataset.latest_version.duplicate_count > 0 ? (
                            <span className="mt-0.5 block text-[11px] text-faint">
                              {formatNumber(dataset.latest_version.duplicate_count)} duplicate
                              {dataset.latest_version.duplicate_count === 1 ? '' : 's'}
                            </span>
                          ) : null}
                        </>
                      ) : (
                        <span className="text-[12px] text-faint">—</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <StatusBadge status={dataset.status} />
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-[12px] text-faint">
                      {formatRelativeDate(dataset.updated_at)}
                    </td>
                    <td className="py-3 pl-3 pr-5">
                      <ChevronRight
                        size={15}
                        className="text-faint transition-colors group-hover:text-subtle"
                        aria-hidden="true"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <DatasetFormModal
        open={createOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        onClose={() => setCreateOpen(false)}
        onSaved={(dataset) => {
          setCreateOpen(false);
          push({ kind: 'success', title: 'Dataset created', description: dataset.name });
          navigate(`/datasets/${dataset.id}`);
        }}
      />
    </div>
  );
}
