import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Blocks, ChevronRight, FolderPlus, Plus, Search, SearchX, Upload } from 'lucide-react';

import { ImportModelModal } from '@/components/models/ImportModelModal';
import { ModelFormModal } from '@/components/models/ModelFormModal';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, modelsApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatCompactNumber, formatNumber, formatRelativeDate, pluralize } from '@/lib/format';
import { SERIES_LABELS, SERIES_OPTIONS, SERIES_TONES } from '@/lib/models';
import type { ModelListResponse, ModelSeries, ModelStatus, Project } from '@/lib/types';

type SeriesFilter = 'all' | ModelSeries;
type StatusFilter = 'all' | ModelStatus;

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
];

function ListSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading models">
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

export function ModelsPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProject = searchParams.get('project') ?? 'all';

  const [data, setData] = useState<ModelListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoaded, setProjectsLoaded] = useState(false);

  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [projectFilter, setProjectFilter] = useState(initialProject);
  const [seriesFilter, setSeriesFilter] = useState<SeriesFilter>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);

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

    modelsApi
      .list({
        project_id: projectFilter === 'all' ? undefined : projectFilter,
        search: query || undefined,
        series: seriesFilter === 'all' ? undefined : seriesFilter,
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
          setError(caught instanceof ApiError ? caught.message : 'Models could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [projectFilter, query, seriesFilter, statusFilter, reloadKey]);

  const hasProjects = projects.length > 0;
  const hasFilters = query !== '' || projectFilter !== 'all' || seriesFilter !== 'all' || statusFilter !== 'all';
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
    setSeriesFilter('all');
    setStatusFilter('all');
    setProject('all');
  };

  const openCreate = () => {
    if (!hasProjects) {
      push({ kind: 'info', title: 'Create a project first', description: 'Models belong to a project.' });
      return;
    }
    setCreateOpen(true);
  };

  const openImport = () => {
    if (!hasProjects) {
      push({ kind: 'info', title: 'Create a project first', description: 'Models belong to a project.' });
      return;
    }
    setImportOpen(true);
  };

  const totalLabel = loading ? 'Loading' : `${data?.total ?? 0} ${pluralize(data?.total ?? 0, 'model')}`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Develop"
        title="Model Studio"
        description="Register model families and immutable architecture versions. Genesis validates every field and computes the parameter count directly from the stored configuration."
        actions={
          <>
            <Button variant="secondary" onClick={openImport} disabled={!projectsLoaded || !hasProjects}>
              <Upload size={14} aria-hidden="true" />
              Import config
            </Button>
            <Button onClick={openCreate} disabled={!projectsLoaded || !hasProjects}>
              <Plus size={15} aria-hidden="true" />
              New model
            </Button>
          </>
        }
      />

      <ContextHelp
        lessonIds={['what-is-a-model', 'creating-a-model-in-model-studio', 'understanding-model-series']}
      />

      <section aria-label="Model registry" className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center xl:justify-between">
          <div className="relative w-full xl:max-w-[300px]">
            <Search
              size={15}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search models…"
              aria-label="Search models by name, identifier, or description"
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
            <select
              value={seriesFilter}
              onChange={(event) => setSeriesFilter(event.target.value as SeriesFilter)}
              aria-label="Filter by series"
              className="control select-control h-8 w-auto text-[12px]"
            >
              <option value="all">All series</option>
              {SERIES_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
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
            title="Models could not be loaded"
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
              title="No models match these filters"
              description="Try a different search term, project, series, or status filter."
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
              description="Models belong to a project. Create a project, then return here to register its first model and architecture version."
              action={
                <Button size="sm" onClick={() => navigate('/projects')}>
                  Go to projects
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={Blocks}
              title="No models registered"
              description="Register a U-Series, D-Series, N-Series, or custom model, then add an immutable version with its architecture, context length, and tokenizer."
              action={
                <>
                  <Button size="sm" onClick={openCreate}>
                    <Plus size={14} aria-hidden="true" />
                    New model
                  </Button>
                  <Button variant="secondary" size="sm" onClick={openImport}>
                    <Upload size={14} aria-hidden="true" />
                    Import config
                  </Button>
                </>
              }
            />
          )
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  <th scope="col" className="py-2.5 pl-5 pr-3 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Model
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Series
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Project
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Versions
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Latest parameters
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Updated
                  </th>
                  <th scope="col" className="w-12 py-2.5 pl-3 pr-5">
                    <span className="sr-only">Open model</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((model) => (
                  <tr key={model.id} className="group transition-colors hover:bg-raised/40">
                    <td className="py-3 pl-5 pr-3">
                      <Link
                        to={`/model-studio/${model.id}`}
                        className="flex min-w-0 items-center gap-3 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-raised font-mono text-[11px] font-medium text-subtle">
                          {model.series === 'custom' ? 'C' : model.series}
                        </span>
                        <span className="min-w-0">
                          <span className="flex items-center gap-2">
                            <span className="truncate text-[13px] font-medium text-ink transition-colors group-hover:text-accent-bright">
                              {model.name}
                            </span>
                            {model.status === 'archived' ? <Badge tone="neutral">Archived</Badge> : null}
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">
                            {model.identifier}
                          </span>
                        </span>
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <Badge tone={SERIES_TONES[model.series]}>{SERIES_LABELS[model.series]}</Badge>
                    </td>
                    <td className="px-3 py-3 text-[12.5px] text-muted">
                      <Link
                        to={`/projects/${model.project_id}`}
                        className="rounded transition-colors hover:text-ink"
                      >
                        {model.project_name}
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11.5px] text-muted">
                      {model.version_count}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      {model.latest_version ? (
                        <span
                          className="font-mono text-[11.5px] text-subtle"
                          title={`${formatNumber(model.latest_version.param_count)} parameters (estimated from config)`}
                        >
                          {formatCompactNumber(model.latest_version.param_count)}
                          <span className="ml-2 text-faint">{model.latest_version.version}</span>
                        </span>
                      ) : (
                        <span className="text-[12px] text-faint">No versions</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-[12px] text-faint">
                      {formatRelativeDate(model.updated_at)}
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

      <ModelFormModal
        open={createOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        onClose={() => setCreateOpen(false)}
        onSaved={(model) => {
          setCreateOpen(false);
          push({ kind: 'success', title: 'Model registered', description: model.name });
          navigate(`/model-studio/${model.id}`);
        }}
      />

      <ImportModelModal
        open={importOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        onClose={() => setImportOpen(false)}
        onSaved={(model) => {
          setImportOpen(false);
          push({
            kind: 'success',
            title: 'Model configuration imported',
            description: model.latest_version
              ? `${model.name} · ${model.latest_version.version}`
              : model.name,
          });
          navigate(`/model-studio/${model.id}`);
        }}
      />
    </div>
  );
}
